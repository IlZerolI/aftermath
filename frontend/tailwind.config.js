export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: "#0b0c0f",
        panel: "#111318",
        elevated: "#171a21",
        border: "#23262f",
        borderStrong: "#343846",
        muted: "#7a7f8c",
        ink: "#e8eaef",
        accent: "rgb(var(--accent-rgb))",
        accentSoft: "rgb(var(--accent-rgb) / 0.1)",
        secondary: "#3ddc97",
        cyan: "#5bc0eb",
        success: "#3ddc97",
        warning: "rgb(var(--accent-rgb))",
        danger: "#ff5a6a",
      },
      fontFamily: {
        sans: ["Space Grotesk", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Consolas", "monospace"],
      },
      boxShadow: {
        none: "none",
      },
      borderRadius: {
        sm: "2px",
        DEFAULT: "4px",
        md: "6px",
        lg: "8px",
        xl: "10px",
        "2xl": "12px",
        full: "9999px",
      },
      backgroundImage: {
        grid: "linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px)",
      },
    },
  },
  plugins: [],
};
