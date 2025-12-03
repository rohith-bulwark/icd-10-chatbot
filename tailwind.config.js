/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./src/**/*.{js,jsx,ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        primary: {
          from: '#667eea',
          to: '#764ba2',
        },
      },
    },
  },
  plugins: [],
}

