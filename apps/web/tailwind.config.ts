import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}", "./components/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        ink: "#070b18",
        panel: "#0d1428",
        cyan: "#67e8f9",
        violet: "#a78bfa",
      },
    },
  },
  plugins: [],
};

export default config;
