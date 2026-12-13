import { useEffect, useState } from "react";
import type { ApiClient } from "../../api/client";
import type { QuestionPage } from "../../api/schema.generated";

export function Questions({ client, workspaceId }: { client: ApiClient; workspaceId: string }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<QuestionPage>();
  const [error, setError] = useState<string>();
  const [editing, setEditing] = useState<string>();
  const [title, setTitle] = useState("");
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let active = true;
    setPage(undefined); setError(undefined);
    void client.getQuestions(offset).then(value => { if (active) setPage(value); }).catch(() => { if (active) setError("Could not load questions."); });
    return () => { active = false; };
  }, [client, offset, version]);
  async function rename(id: string) {
    try { await client.renameQuestion(id, title.trim()); setEditing(undefined); setVersion(value => value + 1); }
    catch { setError("Could not update the title."); }
  }
  return <section aria-labelledby="questions-title"><h2 id="questions-title">Saved questions</h2>
    {error && <p role="alert">{error}</p>}{!page && !error && <p role="status">Loading…</p>}
    {page && (page.questions.length ? <ul>{page.questions.map(question => <li key={question.question_id}>
      <a href={`#/w/${workspaceId}/question/${encodeURIComponent(question.question_id)}/full`}>{question.title}</a> · {question.status} · revision {question.current_revision}
      {editing === question.question_id ? <form onSubmit={event => { event.preventDefault(); void rename(question.question_id); }}><label>New title<input value={title} onChange={event => setTitle(event.target.value)} /></label><button type="submit" disabled={!title.trim()}>Save title</button><button type="button" onClick={() => setEditing(undefined)}>Cancel</button></form> : <button type="button" onClick={() => { setEditing(question.question_id); setTitle(question.title); }}>Rename</button>}
    </li>)}</ul> : <p>No saved questions.</p>)}
    {offset > 0 && <button type="button" onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</button>}{page?.next_offset != null && <button type="button" onClick={() => setOffset(page.next_offset!)}>More questions</button>}
  </section>;
}
