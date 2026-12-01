import { useEffect, useId, useRef, useState } from "react";

import { api } from "../api/client";
import type { Place } from "../api/types";

interface Props {
  label: string;
  marker: "origin" | "destination";
  value: Place | null;
  onChange: (place: Place | null) => void;
  placeholder: string;
}

/** Type-ahead place search: debounced, abortable, keyboard navigable (↑ ↓ Enter Esc). */
export function PlaceInput({ label, marker, value, onChange, placeholder }: Props) {
  const id = useId();
  const [text, setText] = useState(value?.name ?? "");
  const [results, setResults] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const typed = useRef(false);

  // Reflect external changes (presets, swap).
  useEffect(() => {
    typed.current = false;
    setText(value?.name ?? "");
  }, [value]);

  useEffect(() => {
    if (!typed.current) return;
    const q = text.trim();
    if (q.length < 2) {
      setResults([]);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      api
        .geocode(q, controller.signal)
        .then((r) => {
          setResults(r);
          setActive(0);
          setOpen(true);
        })
        .catch(() => undefined)
        .finally(() => setLoading(false));
    }, 220);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [text]);

  const choose = (place: Place) => {
    onChange(place);
    setOpen(false);
  };

  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <div className={`place-box ${value ? "has-value" : ""}`}>
        <span className={`place-marker m-${marker}`} aria-hidden />
        <input
          id={id}
          value={text}
          placeholder={placeholder}
          autoComplete="off"
          role="combobox"
          aria-expanded={open}
          aria-controls={`${id}-list`}
          onChange={(e) => {
            typed.current = true;
            setText(e.target.value);
            if (value) onChange(null);
          }}
          onFocus={() => results.length && setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (!open || !results.length) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((a) => (a + 1) % results.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((a) => (a - 1 + results.length) % results.length);
            } else if (e.key === "Enter") {
              e.preventDefault();
              choose(results[active]);
            } else if (e.key === "Escape") setOpen(false);
          }}
        />
        {loading && <span className="spinner small" aria-hidden />}
      </div>
      {open && results.length > 0 && (
        <ul className="suggestions" id={`${id}-list`} role="listbox">
          {results.map((r, i) => (
            <li
              key={`${r.lat},${r.lon},${i}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? "active" : ""}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(r);
              }}
              onMouseEnter={() => setActive(i)}
            >
              <b>{r.short ?? r.name.split(",")[0]}</b>
              <span>{r.name}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
