import { useState } from "react";
import { MonthCalendar } from "./components/MonthCalendar";
import { PlanHistory } from "./components/PlanHistory";
import { Settings } from "./components/Settings";
import { TopBar } from "./components/TopBar";

type Tab = "calendar" | "history" | "settings";

export default function App() {
  const [tab, setTab] = useState<Tab>("calendar");

  return (
    <div className="min-h-screen bg-neutral-50">
      <TopBar />

      <nav className="border-b border-neutral-200 bg-white">
        <div className="mx-auto flex max-w-6xl gap-1 px-6">
          <Tab id="calendar" tab={tab} setTab={setTab} label="Calendar" />
          <Tab id="history" tab={tab} setTab={setTab} label="Plan history" />
          <Tab id="settings" tab={tab} setTab={setTab} label="Settings" />
        </div>
      </nav>

      <main className="mx-auto max-w-6xl px-6 py-6">
        {tab === "calendar" && <MonthCalendar />}
        {tab === "history" && <PlanHistory />}
        {tab === "settings" && <Settings />}
      </main>
    </div>
  );
}

function Tab({
  id,
  tab,
  setTab,
  label,
}: {
  id: "calendar" | "history" | "settings";
  tab: "calendar" | "history" | "settings";
  setTab: (t: "calendar" | "history" | "settings") => void;
  label: string;
}) {
  const active = tab === id;
  return (
    <button
      onClick={() => setTab(id)}
      className={[
        "border-b-2 px-3 py-2 text-sm font-medium",
        active
          ? "border-neutral-900 text-neutral-900"
          : "border-transparent text-neutral-500 hover:text-neutral-700",
      ].join(" ")}
    >
      {label}
    </button>
  );
}
