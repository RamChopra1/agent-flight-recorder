import { useEffect, useState } from "react";
import { Compare } from "./components/Compare";
import { RunList } from "./components/RunList";
import { RunView } from "./components/RunView";

/** Tiny hash router: #/ (list), #/run/3, #/compare/3/4. */
function useHash(): string[] {
  const read = () => window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [parts, setParts] = useState(read);
  useEffect(() => {
    const onChange = () => setParts(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return parts;
}

export function App() {
  const [page, a, b] = useHash();
  let content = <RunList />;
  if (page === "run" && a) content = <RunView id={Number(a)} />;
  if (page === "compare" && a && b) content = <Compare a={Number(a)} b={Number(b)} />;
  return (
    <>
      <header className="topbar">
        <a href="#/">Flight recorder</a>
      </header>
      <main>{content}</main>
    </>
  );
}
