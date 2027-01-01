/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: 'rgb(var(--color-canvas) / <alpha-value>)',
        surface: 'rgb(var(--color-surface) / <alpha-value>)',
        subtle: 'rgb(var(--color-subtle) / <alpha-value>)',
        hairline: 'rgb(var(--color-border) / <alpha-value>)',
        ink: {
          DEFAULT: 'rgb(var(--color-ink-primary) / <alpha-value>)',
          muted: 'rgb(var(--color-ink-secondary) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'rgb(var(--color-accent) / <alpha-value>)',
          deep: 'rgb(var(--color-accent-deep) / <alpha-value>)',
          soft: 'rgb(var(--color-accent-soft) / <alpha-value>)',
        },
        gold: {
          DEFAULT: 'rgb(var(--color-gold) / <alpha-value>)',
          soft: 'rgb(var(--color-gold-soft) / <alpha-value>)',
        },
        stock: {
          DEFAULT: 'rgb(var(--color-stock) / <alpha-value>)',
          soft: 'rgb(var(--color-stock-soft) / <alpha-value>)',
        },
        magnet: {
          DEFAULT: 'rgb(var(--color-magnet) / <alpha-value>)',
          soft: 'rgb(var(--color-magnet-soft) / <alpha-value>)',
        },
        ltx: {
          DEFAULT: 'rgb(var(--color-ltx) / <alpha-value>)',
          soft: 'rgb(var(--color-ltx-soft) / <alpha-value>)',
        },
        danger: {
          DEFAULT: 'rgb(var(--color-danger) / <alpha-value>)',
          soft: 'rgb(var(--color-danger-soft) / <alpha-value>)',
        },
      },
      fontFamily: {
        display: ['var(--font-display)'],
        sans: ['var(--font-body)'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      borderRadius: {
        'theme-card': 'var(--radius-card)',
        'theme-media': 'var(--radius-media)',
        'theme-input': 'var(--radius-input)',
        'theme-pill': 'var(--radius-pill)',
      },
      boxShadow: {
        'theme-card': 'var(--shadow-card)',
        'theme-btn': 'var(--shadow-btn)',
        'theme-input': 'var(--shadow-input)',
      },
      maxWidth: {
        stage: 'var(--stage-max-width)',
      },
    },
  },
  plugins: [],
};
