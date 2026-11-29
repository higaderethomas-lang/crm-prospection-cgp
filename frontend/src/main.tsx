// En premier : son écouteur `popstate` doit précéder celui du routeur (RF-CTRL-B1).
import "@/hooks/useGardeSortie";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import "./index.css";

createRoot(document.getElementById("root")!).render(<App />);
