import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Cascadia Code", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        bg: "var(--tm-bg)",
        surface: "var(--tm-surface)",
        "surface-elevated": "var(--tm-surface-elevated)",
        border: "var(--tm-border)",
        "text-primary": "var(--tm-text-primary)",
        "text-muted": "var(--tm-text-muted)",
        success: "#2FBF71",
        warning: "#E0A100",
        danger: "#E5484D",
        "ai-accent": "#7C5CFF",
        "infra-accent": "#2AA1AF",
      },
      borderRadius: {
        card: "10px",
        badge: "6px",
      },
    },
  },
  plugins: [],
};

export default config;
