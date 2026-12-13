import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        canvas: "#F8FAFD",
        surface: "#FFFFFF",
        subtle: "#F2F5FA",
        sidebar: "#0B1120",
        ink: {
          DEFAULT: "#061B31",
          secondary: "#475569",
          muted: "#64748D",
        },
        line: {
          DEFAULT: "#E5EDF5",
          strong: "#CBD5E1",
        },
        accent: {
          DEFAULT: "#4F46E5",
          hover: "#4338CA",
          soft: "#EEF2FF",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(6, 27, 49, 0.04)",
      },
    },
  },
  plugins: [],
} satisfies Config;

