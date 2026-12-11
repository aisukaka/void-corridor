/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        void: {
          950: "#070910",
          900: "#0d111c",
          800: "#151b2c",
          700: "#1f2840",
        },
      },
    },
  },
  plugins: [],
};
