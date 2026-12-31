/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        primary: {
          50: '#E3F6EE',
          100: '#CDEFE0',
          200: '#A3E2C8',
          300: '#4BDDAE',
          400: '#2FD09C',
          500: '#17B47E',
          600: '#0B7F56',
          700: '#086546',
          800: '#0A5039',
          900: '#16352A',
          950: '#06231A',
        },
        surface: {
          50: '#F8FBFA',
          100: '#F2F6F4',
          200: '#E6ECE9',
          300: '#CBD5D0',
          400: '#A4AFAB',
          500: '#56625E',
          600: '#46524D',
          700: '#2A3135',
          800: '#20262A',
          900: '#171B1E',
          950: '#0D1012',
        },
        // Money in and warnings. Only these shades change; the rest stay Tailwind's.
        emerald: { 400: '#4BDDAE', 500: '#17B47E', 600: '#0A7850' },
        red: { 400: '#FF9B84', 500: '#D1442B', 600: '#BC341D' },
      },
      fontFamily: {
        sans: ['Figtree', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace'],
      },
      boxShadow: {
        soft: '0 1px 2px rgba(16,40,32,.05), 0 10px 28px rgba(16,40,32,.06)',
        'soft-dark': '0 1px 2px rgba(0,0,0,.4)',
      },
      animation: {
        'fade-in': 'fadeIn 0.5s ease-out',
        'slide-up': 'slideUp 0.3s ease-out',
        'slide-in-right': 'slideInRight 0.3s ease-out',
        'scale-in': 'scaleIn 0.2s ease-out',
        pulse: 'pulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(10px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
        slideInRight: {
          '0%': { transform: 'translateX(20px)', opacity: '0' },
          '100%': { transform: 'translateX(0)', opacity: '1' },
        },
        scaleIn: {
          '0%': { transform: 'scale(0.95)', opacity: '0' },
          '100%': { transform: 'scale(1)', opacity: '1' },
        },
      },
    },
  },
  plugins: [require('@tailwindcss/typography')],
};
