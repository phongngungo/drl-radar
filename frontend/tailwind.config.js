/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Be Vietnam Pro"', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        hust: {
          DEFAULT: '#B91C1C',
          hover: '#991B1B',
          tint: '#FEF2F2',
          darkTint: '#2C1215',
        },
        canvas: {
          light: '#F7F7F5',
          dark: '#0F0F12',
        },
        surface: {
          light: '#FFFFFF',
          dark: '#18181B',
        },
        subtle: {
          light: '#EFEFEB',
          dark: '#222226',
        },
        line: {
          light: '#E4E4E0',
          dark: '#27272A',
        },
      },
    },
  },
  plugins: [],
}
