export interface ThemePreset {
  id: string;
  name: string;
  rgb: string;
  description: string;
}

export const THEME_PRESETS: ThemePreset[] = [
  { id: "amber", name: "Amber control", rgb: "245 165 36", description: "Default industrial control room." },
  { id: "cyan", name: "Cyan signal", rgb: "91 192 235", description: "Cool, high-contrast telemetry." },
  { id: "emerald", name: "Emerald ops", rgb: "61 220 151", description: "Calm operational status." },
  { id: "rose", name: "Rose alert", rgb: "255 90 106", description: "High-attention incident mode." },
  { id: "violet", name: "Violet night", rgb: "167 139 250", description: "Low-light analysis mode." },
];

export function applyTheme(id: string) {
  const preset = THEME_PRESETS.find((theme) => theme.id === id) ?? THEME_PRESETS[0];
  document.documentElement.style.setProperty("--accent-rgb", preset.rgb);
  localStorage.setItem("aftermath-theme", preset.id);
}

export function getSavedTheme() {
  return localStorage.getItem("aftermath-theme") || "amber";
}
