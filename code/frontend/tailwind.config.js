/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        up: '#E5484D',
        down: '#12A594',
      },
    },
  },
  plugins: [],
}
