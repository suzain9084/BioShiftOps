import { useEffect, useState } from "react";
import { api } from "../api";
import { Banner, Page } from "../components";

export default function Plan() {
  const [plan, setPlan] = useState(null);
  const [open, setOpen] = useState(1);
  const [error, setError] = useState("");
  useEffect(() => { api("/api/plan").then(setPlan).catch((err) => setError(err.message)); }, []);
  if (!plan) return <Page title="Eight-month plan"><Banner error={error} /></Page>;
  return (
    <Page kicker="Two students · eight months" title="Delivery plan">
      <Banner error={error} />
      <div className="grid cards-2">
        {plan.milestones.map((milestone) => (
          <article className="card" key={milestone.id}>
            <p className="kicker">{milestone.id} · {milestone.when}</p>
            <h2>{milestone.title}</h2>
            <p>{milestone.statement}</p>
          </article>
        ))}
      </div>
      <div className="card" style={{ marginTop: 14 }}>
        {plan.effort.map((item) => <div key={item.area}>{item.area}: {item.share}</div>)}
      </div>
      {plan.months.map((month) => (
        <article className="card" key={month.month} style={{ marginTop: 12 }}>
          <button className="ghost" onClick={() => setOpen(open === month.month ? 0 : month.month)}>Month {month.month} — {month.title}</button>
          <p>{month.goal}</p>
          {open === month.month && (
            <>
              <p><strong>Student 1 · data / MLOps.</strong> {month.student_1.join(" · ")}</p>
              <p><strong>Student 2 · web / platform.</strong> {month.student_2.join(" · ")}</p>
              <p><strong>Shared.</strong> {month.shared.join(" · ")}</p>
              <p><strong>Deliverables.</strong> {month.deliverables.join(" · ")}</p>
              {month.weeks.map((week) => (
                <div key={week.week}><strong>Week {week.week} · {week.focus}.</strong> {week.tasks.join(" ")}</div>
              ))}
            </>
          )}
        </article>
      ))}
    </Page>
  );
}
