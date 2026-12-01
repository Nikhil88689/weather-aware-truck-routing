import type { Bands, HeatmapResponse } from "../api/types";
import { bandScore, HEAT_LUT, LUT_SIZE } from "./risk";

export type HeatMetric = "risk" | "wind" | "rain" | "snow";

/** Output is drawn at this multiple of the grid and softly blurred, so cell edges never show. */
const UPSCALE = 4;
const BLUR_PX = 2.5;

const mercY = (lat: number) => (Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) * 180) / Math.PI;

export interface CellReading {
  wind: number | null;
  gust: number | null;
  rain: number | null;
  snow: number | null;
  risk: number | null;
}

/**
 * Paints the corridor forecast into a canvas with one pixel per grid cell.
 *
 * The backend grid is regular in Web-Mercator, so the canvas can be draped on
 * the map as an image source: pixels align with the basemap, the GPU's linear
 * filtering turns cells into a smooth field, and a repaint touches only a few
 * hundred pixels — scrubbing the 0–48 h slider costs well under a millisecond.
 * Fractional hours blend the two neighbouring forecast hours.
 */
export class HeatmapPainter {
  /** One pixel per grid cell. */
  private readonly grid: HTMLCanvasElement;
  /** Upscaled, blurred copy that is draped on the map. */
  readonly canvas: HTMLCanvasElement;
  private readonly out: CanvasRenderingContext2D;
  readonly coordinates: [[number, number], [number, number], [number, number], [number, number]];
  private readonly ctx: CanvasRenderingContext2D;
  private readonly image: ImageData;
  private readonly cellIndex: Int32Array;
  private readonly yNorth: number;

  constructor(
    private readonly data: HeatmapResponse,
    private readonly bands: Partial<Record<"wind" | "rain" | "snow", Bands>>,
  ) {
    const { nx, ny, bounds } = data.grid;
    this.grid = document.createElement("canvas");
    this.grid.width = nx;
    this.grid.height = ny;
    this.ctx = this.grid.getContext("2d")!;
    this.canvas = document.createElement("canvas");
    this.canvas.width = nx * UPSCALE;
    this.canvas.height = ny * UPSCALE;
    this.out = this.canvas.getContext("2d")!;
    this.out.imageSmoothingEnabled = true;
    this.out.imageSmoothingQuality = "high";
    this.image = this.ctx.createImageData(nx, ny);
    this.cellIndex = new Int32Array(nx * ny).fill(-1);
    data.cells.forEach(([i, j], idx) => (this.cellIndex[j * nx + i] = idx));
    this.yNorth = mercY(bounds.north);
    this.coordinates = [
      [bounds.west, bounds.north],
      [bounds.east, bounds.north],
      [bounds.east, bounds.south],
      [bounds.west, bounds.south],
    ];
  }

  get maxHour(): number {
    return this.data.hours - 1;
  }

  paint(hour: number, metric: HeatMetric): void {
    const series = this.data.series[metric];
    const bands = metric === "risk" ? undefined : this.bands[metric];
    const h0 = Math.max(0, Math.min(this.maxHour, Math.floor(hour)));
    const h1 = Math.min(this.maxHour, h0 + 1);
    const t = hour - h0;
    const px = this.image.data;
    const nx = this.data.grid.nx;
    px.fill(0);
    this.data.cells.forEach(([i, j], idx) => {
      const row = series[idx];
      const a = row[h0];
      const b = row[h1];
      if (a == null && b == null) return;
      const value = a == null ? b! : b == null ? a : a + (b - a) * t;
      const score = bands ? bandScore(bands, value) : value;
      const k = Math.min(LUT_SIZE - 1, Math.max(0, Math.round((score / 4) * (LUT_SIZE - 1)))) * 4;
      const p = (j * nx + i) * 4;
      px[p] = HEAT_LUT[k];
      px[p + 1] = HEAT_LUT[k + 1];
      px[p + 2] = HEAT_LUT[k + 2];
      px[p + 3] = HEAT_LUT[k + 3];
    });
    this.ctx.putImageData(this.image, 0, 0);
    this.out.clearRect(0, 0, this.canvas.width, this.canvas.height);
    this.out.filter = `blur(${BLUR_PX}px)`;
    this.out.drawImage(this.grid, 0, 0, this.canvas.width, this.canvas.height);
    this.out.filter = "none";
  }

  /** Forecast at a map position for the hover read-out, or null outside the corridor. */
  readingAt(lon: number, lat: number, hour: number): CellReading | null {
    const { nx, ny, step_deg, bounds } = this.data.grid;
    const i = Math.floor((lon - bounds.west) / step_deg);
    const j = Math.floor((this.yNorth - mercY(lat)) / step_deg);
    if (i < 0 || j < 0 || i >= nx || j >= ny) return null;
    const idx = this.cellIndex[j * nx + i];
    if (idx < 0) return null;
    const h = Math.max(0, Math.min(this.maxHour, Math.round(hour)));
    const s = this.data.series;
    return { wind: s.wind[idx][h], gust: s.gust[idx][h], rain: s.rain[idx][h], snow: s.snow[idx][h], risk: s.risk[idx][h] };
  }
}
