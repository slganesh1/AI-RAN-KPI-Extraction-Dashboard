export default {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ran: {
          bg:      "rgb(var(--ran-bg-rgb) / <alpha-value>)",
          surface: "rgb(var(--ran-surface-rgb) / <alpha-value>)",
          card:    "rgb(var(--ran-card-rgb) / <alpha-value>)",
          border:  "rgb(var(--ran-border-rgb) / <alpha-value>)",
          accent:  "rgb(var(--ran-accent-rgb) / <alpha-value>)",
          success: "rgb(var(--ran-success-rgb) / <alpha-value>)",
          warning: "rgb(var(--ran-warning-rgb) / <alpha-value>)",
          danger:  "rgb(var(--ran-danger-rgb) / <alpha-value>)",
          muted:   "rgb(var(--ran-muted-rgb) / <alpha-value>)",
          text:    "rgb(var(--ran-text-rgb) / <alpha-value>)",
        },
      },
      fontFamily: {
        mono: ["JetBrains Mono", "Fira Code", "monospace"],
      },
    },
  },
  plugins: [],
};
