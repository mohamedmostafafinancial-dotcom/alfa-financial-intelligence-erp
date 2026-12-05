import type { Config } from "tailwindcss";
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: { extend: { colors: { navy: "#1F3864", navyLight: "#2A4A7F", gold: "#BF9000", sand: "#F7F4ED" } } },
  plugins: [],
};
export default config;
