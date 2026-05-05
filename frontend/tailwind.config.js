/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "monospace"],
      },
      colors: {
        // workout type bands — muted, restrained, Linear-inspired
        workout: {
          easy: "#86b09b",       // muted green
          long: "#5b8db8",       // blue
          threshold: "#d6a85a",  // amber
          vo2max: "#c45b5b",     // red
          recovery: "#9a9a9a",   // gray
          rest: "#dcdcdc",
          race: "#7c5bbf",       // purple, race-pace / race day
          strides: "#8aa67a",
        },
      },
    },
  },
  plugins: [],
};
