import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}", "./components/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        void: "#070510",
        studio: "#0d091c",
        ink: "#070510",
        panel: "#140f29",
        elevated: "#1c1538",
        violet: {
          DEFAULT: "#8b5cf6",
          soft: "#a78bfa",
          lilac: "#c4b5fd",
        },
        cyan: "#67e8f9",
      },
      borderRadius: {
        sm: "8px",
        md: "12px",
        lg: "16px",
        xl: "22px",
      },
    },
  },
  plugins: [],
};

export default config;
