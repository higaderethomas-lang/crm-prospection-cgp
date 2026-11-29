import type { Config } from "tailwindcss";
import tailwindcssAnimate from "tailwindcss-animate";
import tailwindcssTypography from "@tailwindcss/typography";
import plugin from "tailwindcss/plugin";

export default {
  // Survols uniquement sur les appareils qui survolent (pas de hover collé au tap).
  future: { hoverOnlyWhenSupported: true },
  darkMode: ["class"],
  // Les tests ne servent aucune classe au bundle : lus comme sources, ils
  // faisaient émettre des classes fantômes (`[&_${balise}]`, alerte CSS du build).
  content: [
    "./pages/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./app/**/*.{ts,tsx}",
    "./src/**/*.{ts,tsx}",
    "!./src/test/**",
  ],
  prefix: "",
  theme: {
    container: {
      center: true,
      padding: "2rem",
      screens: {
        "2xl": "1400px",
      },
    },
    extend: {
      fontFamily: {
        sans: ["system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue", "Arial", "sans-serif"],
        display: ["system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue", "Arial", "sans-serif"],
      },
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        popover: {
          DEFAULT: "hsl(var(--popover))",
          foreground: "hsl(var(--popover-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
        sidebar: {
          DEFAULT: "hsl(var(--sidebar-background))",
          foreground: "hsl(var(--sidebar-foreground))",
          primary: "hsl(var(--sidebar-primary))",
          "primary-foreground": "hsl(var(--sidebar-primary-foreground))",
          accent: "hsl(var(--sidebar-accent))",
          "accent-foreground": "hsl(var(--sidebar-accent-foreground))",
          border: "hsl(var(--sidebar-border))",
          ring: "hsl(var(--sidebar-ring))",
        },
        marque: {
          gold: "hsl(var(--marque-gold))",
          "gold-light": "hsl(var(--marque-gold-light))",
          green: "hsl(var(--marque-green))",
          "green-light": "hsl(var(--marque-green-light))",
          beige: "hsl(var(--marque-beige))",
          "beige-warm": "hsl(var(--marque-beige-warm))",
          success: "hsl(var(--marque-success))",
          warning: "hsl(var(--marque-warning))",
          "warning-texte": "hsl(var(--marque-warning-texte))",
          "success-texte": "hsl(var(--marque-success-texte))",
          info: "hsl(var(--marque-info))",
        },
        kpi: {
          vert: "hsl(var(--kpi-vert))",
          or: "hsl(var(--kpi-or))",
        },
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
        /* Rayon des cartes flottantes. */
        card: "var(--radius-card)",
      },
      boxShadow: {
        /* Ombres à deux niveaux des cartes et des pilules : jetons définis dans
           index.css. `pilule` porte l'action principale vert profond,
           `pilule-or` reste disponible pour les accents dorés. */
        card: "var(--shadow-card)",
        "card-hover": "var(--shadow-card-hover)",
        pilule: "var(--shadow-pilule)",
        "pilule-or": "var(--shadow-pilule-or)",
        /* Surfaces flottantes : `flottant` pour les fenêtres et
           tiroirs, `menu` pour menus, sélecteurs, popovers et infobulles. */
        flottant: "var(--shadow-flottant)",
        menu: "var(--shadow-menu)",
      },
      keyframes: {
        "accordion-down": {
          from: { height: "0" },
          to: { height: "var(--radix-accordion-content-height)" },
        },
        "accordion-up": {
          from: { height: "var(--radix-accordion-content-height)" },
          to: { height: "0" },
        },
        "fade-in": {
          from: { opacity: "0" },
          to: { opacity: "1" },
        },
      },
      animation: {
        "accordion-down": "accordion-down 0.2s ease-out",
        "accordion-up": "accordion-up 0.2s ease-out",
        "fade-in": "fade-in 200ms cubic-bezier(0.23,1,0.32,1) forwards",
      },
    },
  },
  /* @tailwindcss/typography : les classes `prose` de l'éditeur de documents
     réglementaires ne produisaient rien sans lui, et le preflight remet
     `ul, ol { list-style: none }` - les listes à puces étaient invisibles à
     l'écran alors que le PDF les rendait. Aucun autre usage de `prose` dans
     src/ : la charte n'est pas touchée. */
  /* Variante `solide:` : s'applique quand l'utilisateur a
     demandé moins de transparence à son système. Les surfaces de verre de
     `components/ui` y redeviennent pleines et sans flou (voir index.css). */
  plugins: [
    tailwindcssAnimate,
    tailwindcssTypography,
    plugin(({ addVariant }) => {
      addVariant("solide", "@media (prefers-reduced-transparency: reduce)");
    }),
  ],
} satisfies Config;
