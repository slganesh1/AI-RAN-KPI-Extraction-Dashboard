import { useEffect } from "react";
import { useNavigate } from "react-router-dom";

const TAB_ROUTES = [
  "/",
  "/realtime",
  "/cells",
  "/map",
  "/alerts",
  "/rca",
  "/prediction",
  "/copilot",
];

export function useKeyboardShortcuts(options: { onShowShortcuts: () => void }) {
  const navigate = useNavigate();

  useEffect(() => {
    function handle(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      if (
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.isContentEditable
      ) return;

      if (e.key === "Escape") {
        // handled by individual modals
        return;
      }

      if (e.key === "?") {
        options.onShowShortcuts();
        return;
      }

      const num = parseInt(e.key);
      if (!isNaN(num) && num >= 1 && num <= TAB_ROUTES.length) {
        navigate(TAB_ROUTES[num - 1]);
      }
    }

    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, [navigate, options]);
}
