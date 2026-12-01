import { useEffect, useState } from "react";
import { api } from "../api";
import { Banner, Loading, Page } from "../components";
import { btnGhost, card, cards2, grid, kicker } from "../ui";

export default function Plan() {
  const [plan, setPlan] = useState(null);
  const [open, setOpen] = useState(1);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    api("/api/plan").then(setPlan).catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, []);
  if (loading && !plan) return <Page title="Eight-month plan"><Banner error={error} /><Loading label="Loading the plan…" /></Page>;
  if (!plan) return <Page title="Eight-month plan"><Banner error={error} /></Page>;
  return (
    <Page kicker="Two students · eight months" title="Delivery plan">
      <Banner error={error} />
      <div className={`${grid} ${cards2}`}>
        {plan.milestones.map((milestone) => (
          <article className={card} key={milestone.id}>
            <p className={kicker}>{milestone.id} · {milestone.when}</p>
            <h2>{milestone.title}</h2>
            <p>{milestone.statement}</p>
          </article>
        ))}
      </div>
      <div className={`${card} mt-3.5`}>
        {plan.effort.map((item) => <div key={item.area}>{item.area}: {item.share}</div>)}
      </div>
      {plan.months.map((month) => (
        <article className={`${card} mt-3`} key={month.month}>
          <button className={btnGhost} onClick={() => setOpen(open === month.month ? 0 : month.month)}>Month {month.month} — {month.title}</button>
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
