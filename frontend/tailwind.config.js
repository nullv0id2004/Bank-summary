/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        // "Ledger Paper" palette — warm bone surfaces, warm ink, the workbook's blue.
        paper: '#F1EDE4',
        surface: '#FBFAF5',
        'surface-sunk': '#F0EBE0',
        ink: {
          DEFAULT: '#211F1B',
          soft: '#5A554B',
          faint: '#6F695C', // WCAG AA on the paper/surface backgrounds (≥4.5:1)
        },
        line: {
          DEFAULT: '#E4DECF',
          strong: '#D3CABA',
        },
        accent: {
          DEFAULT: '#1F4E79',
          soft: '#2E628F',
          ghost: '#E7EDF3',
        },
        credit: {
          DEFAULT: '#2E6B4C',
          bg: '#E9F1EB',
        },
        debit: {
          DEFAULT: '#A8432C',
          bg: '#F6E9E3',
        },
        warn: {
          DEFAULT: '#936314',
          bg: '#F6EEDC',
        },
      },
      fontFamily: {
        display: ['Fraunces', 'ui-serif', 'Georgia', 'serif'],
        sans: ['"Hanken Grotesk"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"Spline Sans Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(33, 31, 27, 0.04), 0 8px 24px -12px rgba(33, 31, 27, 0.12)',
        lift: '0 2px 6px rgba(33, 31, 27, 0.06), 0 18px 40px -16px rgba(33, 31, 27, 0.18)',
      },
      letterSpacing: {
        eyebrow: '0.22em',
      },
      keyframes: {
        shimmer: {
          '0%': { transform: 'translateX(-100%)' },
          '100%': { transform: 'translateX(100%)' },
        },
      },
      animation: {
        shimmer: 'shimmer 1.6s ease-in-out infinite',
      },
    },
  },
  plugins: [],
}
