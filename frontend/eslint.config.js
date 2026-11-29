import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist"] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
      // Un symbole non lu est une DÉRIVE, pas un détail. Sans cette règle (ni
      // `noUnusedLocals`), rien dans la CI ne voit un import mort, et ils
      // s'accumulent sans qu'aucune passe ne les signale.
      //
      // `_` comme préfixe reste la sortie explicite : un paramètre qu'on doit
      // déclarer sans le lire (signature imposée, destructuration positionnelle)
      // se nomme `_quelquechose`, et il se voit en relecture.
      "@typescript-eslint/no-unused-vars": [
        "error",
        {
          argsIgnorePattern: "^_",
          varsIgnorePattern: "^_",
          caughtErrorsIgnorePattern: "^_",
          destructuredArrayIgnorePattern: "^_",
        },
      ],
    },
  },
  {
    // shadcn livré : chaque primitive exporte ses variantes (`buttonVariants`,
    // `badgeVariants`...) à côté du composant, par construction. Le
    // rafraîchissement à chaud n'y gagne rien, l'avertissement n'y dit rien.
    files: ["src/components/ui/**/*.{ts,tsx}"],
    rules: { "react-refresh/only-export-components": "off" },
  },
);
