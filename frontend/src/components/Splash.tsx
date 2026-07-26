import { useEffect, useState } from "react";

export function Splash({ onDone }: { onDone: () => void }) {
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    const t1 = setTimeout(() => setLeaving(true), 700);
    const t2 = setTimeout(onDone, 1050);
    return () => { clearTimeout(t1); clearTimeout(t2); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className={`splash-screen ${leaving ? "splash-fade-out" : ""}`}>
      <div className="splash-mark">H</div>
      <div className="splash-wordmark">Homeo<span>Clinic</span> AI</div>
      <div className="splash-sub">Gujarati-first AI case-taking</div>
    </div>
  );
}
