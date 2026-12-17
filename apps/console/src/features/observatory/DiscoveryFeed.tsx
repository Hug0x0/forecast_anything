import type { EventRecord, Watch } from "../../api/schema.generated";
import { formatUtc } from "../../format";

type Props = {
  watches: Watch[];
  events: EventRecord[];
  onSelectRun?: (runId: string) => void;
  onToggleWatch?: (watch: Watch) => void;
};

const lifecycleLabels: Record<Watch["lifecycle"], string> = {
  candidate: "Candidate",
  evaluating: "Evaluating",
  active: "Watched",
  paused: "Paused",
  unsupported: "Unsupported",
};

const qualityLabels: Record<Watch["quality"], string> = {
  provisional: "Provisional",
  usable: "Usable",
  stale: "Expired",
  degraded: "Degraded",
};

const templateTitles: Record<string, string> = {
  expected_deviation: "Deviation from expected behavior",
  forecast_change: "Forecast change",
  declared_limit: "Possible breach of a declared limit",
};

function uniqueByCursor(events: EventRecord[]): EventRecord[] {
  const cursors = new Map<number, EventRecord>();
  for (const event of events) {
    if (!cursors.has(event.cursor)) cursors.set(event.cursor, event);
  }
  return [...cursors.values()].sort(
    (left, right) => left.cursor - right.cursor,
  );
}

export function DiscoveryFeed({
  watches,
  events,
  onSelectRun,
  onToggleWatch,
}: Props) {
  const uniqueEvents = uniqueByCursor(events);
  return (
    <section className="feed-card" aria-labelledby="discovery-feed-title">
      <div className="section-heading">
        <div>
          <h2 id="discovery-feed-title">Watches and history</h2>
        </div>
        <span className="count-pill">{uniqueEvents.length} unique events</span>
      </div>
      <div className="feed-columns">
        <section aria-labelledby="watches-title">
          <h3 id="watches-title">Watched questions</h3>
          {watches.length === 0 ? (
            <p className="muted">
              New questions will appear here after evaluation.
            </p>
          ) : (
            <ul className="watch-list">
              {watches.map((watch) => {
                const candidate = watch.candidate;
                const title = candidate
                  ? templateTitles[candidate.template_id]
                  : undefined;
                return (
                  <li key={watch.watch_id}>
                    <div className="watch-title">
                      <strong>
                        {title ?? candidate?.reason ?? watch.candidate_id}
                      </strong>
                      <span className={`quality-chip quality-${watch.quality}`}>
                        {qualityLabels[watch.quality]}
                      </span>
                    </div>
                    {title && candidate?.reason && (
                      <p className="watch-reason">Reason: {candidate.reason}</p>
                    )}
                    {watch.migration_reason === "required_provider_migration" && <p>Previous model: update the source and create a new question for the default model.</p>}
                    <p className="watch-meta">
                      {lifecycleLabels[watch.lifecycle]}{" "}
                      <span aria-hidden="true">·</span> priority{" "}
                      {watch.priority}
                    </p>
                    {onToggleWatch && (
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => onToggleWatch(watch)}
                      >
                        {watch.muted
                          ? "Unmute notifications"
                          : "Mute notifications"}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>
        <details className="event-history">
          <summary id="events-title">History</summary>
          {uniqueEvents.length === 0 ? (
            <p className="muted">No updates recorded.</p>
          ) : (
            <ol className="event-list">
              {uniqueEvents.map((event) => (
                <li key={event.cursor}>
                  <span className="event-marker" aria-hidden="true" />
                  <div>
                    <span className="event-kind">
                      {event.kind.replaceAll("_", " ")}
                    </span>
                    {onSelectRun ? (
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => onSelectRun(event.run_id)}
                      >
                        Open run {event.run_id}
                      </button>
                    ) : (
                      <span>Run {event.run_id}</span>
                    )}
                  </div>
                  <time>
                    {typeof event.payload.emitted_at === "string"
                      ? formatUtc(event.payload.emitted_at)
                      : `#${event.cursor}`}
                  </time>
                </li>
              ))}
            </ol>
          )}
        </details>
      </div>
    </section>
  );
}
