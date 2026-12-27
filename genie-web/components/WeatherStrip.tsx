"use client";

import { useEffect, useRef, useState } from "react";

// Mean restaurant coordinates per city computed from data/restaurants.json (n=20 each).
const CITY_COORDS: Record<string, { lat: number; lon: number }> = {
  Bengaluru: { lat: 12.968, lon: 77.5871 },
  Chennai: { lat: 13.0689, lon: 80.2747 },
  Delhi: { lat: 28.6225, lon: 77.2146 },
  Hyderabad: { lat: 17.3892, lon: 78.4804 },
  Mumbai: { lat: 19.059, lon: 72.8782 },
  Pune: { lat: 18.5116, lon: 73.8745 },
};

const CACHE_TTL_MS = 30 * 60 * 1000;
const FETCH_TIMEOUT_MS = 5000;

type WeatherData = {
  tempC: number;
  code: number;
  fetchedAt: number;
};

type WeatherInfo = {
  label: string;
  isWet: boolean;
};

function describeWeather(code: number): WeatherInfo {
  if (code === 0) return { label: "Clear", isWet: false };
  if (code >= 1 && code <= 3) return { label: "Cloudy", isWet: false };
  if (code === 45 || code === 48) return { label: "Fog", isWet: false };
  if (code >= 51 && code <= 55) return { label: "Light rain", isWet: true };
  if ((code >= 56 && code <= 67) || (code >= 80 && code <= 82)) return { label: "Rain", isWet: true };
  if (code >= 95 && code <= 99) return { label: "Storm", isWet: true };
  return { label: "Mild", isWet: false };
}

function buildSuggestions(tempC: number, isWet: boolean, hour: number): string[] {
  const chips: string[] = [];
  if (isWet) {
    chips.push("Hot soup or filter coffee under ₹300");
  } else if (tempC > 30) {
    chips.push("Something cold and light");
  } else {
    chips.push("Something filling under ₹500");
  }
  if (hour >= 6 && hour <= 11) {
    chips.push("Breakfast options");
  } else if (hour >= 18 && hour <= 23) {
    chips.push("Dinner ideas");
  }
  return chips;
}

type Props = {
  city: string | null;
  onPick: (suggestion: string) => void;
};

export function WeatherStrip({ city, onPick }: Props) {
  const cacheRef = useRef<Record<string, WeatherData>>({});
  const [weather, setWeather] = useState<{ city: string; data: WeatherData } | null>(null);

  useEffect(() => {
    if (!city || !(city in CITY_COORDS)) {
      setWeather(null);
      return;
    }

    const cached = cacheRef.current[city];
    if (cached && Date.now() - cached.fetchedAt < CACHE_TTL_MS) {
      setWeather({ city, data: cached });
      return;
    }

    const { lat, lon } = CITY_COORDS[city];
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
    let cancelled = false;

    const url = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current=temperature_2m,weather_code`;
    fetch(url, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((json: { current?: { temperature_2m?: unknown; weather_code?: unknown } } | null) => {
        if (cancelled) return;
        const temp = json?.current?.temperature_2m;
        const code = json?.current?.weather_code;
        if (typeof temp !== "number" || typeof code !== "number") {
          setWeather(null);
          return;
        }
        const entry: WeatherData = { tempC: Math.round(temp), code, fetchedAt: Date.now() };
        cacheRef.current[city] = entry;
        setWeather({ city, data: entry });
      })
      .catch(() => {
        if (!cancelled) setWeather(null);
      })
      .finally(() => {
        window.clearTimeout(timer);
      });

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [city]);

  if (!city || !weather || weather.city !== city) return null;

  const info = describeWeather(weather.data.code);
  const suggestions = buildSuggestions(weather.data.tempC, info.isWet, new Date().getHours());

  return (
    <div className="weather-strip" aria-label="Weather-aware food suggestions">
      <span className="weather-badge font-mono">
        {city} · {weather.data.tempC}°C · {info.label}
      </span>
      <div className="weather-chips">
        {suggestions.map((text) => (
          <button
            key={text}
            type="button"
            className="weather-chip"
            onClick={() => onPick(text)}
            title="Fill composer with this suggestion"
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}
