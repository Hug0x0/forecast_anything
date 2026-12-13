import { useState } from "react";
import { shortId } from "./receipt/format";
import type { Block, Caption, Receipt } from "./receipt/types";
import type { ChartGeometry } from "./receipt/chart";
import { MADE_WITH, REPO_LABEL, REPO_URL } from "./receipt/brand";
import markup from "../../../../src/forecast_anything/mcp_adapter/icon.svg?raw";

type Props = {
  receipt: Receipt;
  status: string | undefined;
  onSave: () => void;
  onCopy: () => void;
  onOpenBrowser?: () => void;
};

const KIND_LABEL: Record<Receipt["kind"], string> = { report: "Backtest report", run: "Forecast", question: "Question" };

export function Sheet({ receipt, status, onSave, onCopy, onOpenBrowser }: Props) {
  return (
    <article className="sheet" aria-labelledby="receipt-verdict">
      <header className="masthead">
        {/* biome-ignore lint/security/noDangerouslySetInnerHtml: the markup is the SVG mark bundled at build time */}
        <span className="mark" aria-hidden="true" dangerouslySetInnerHTML={{ __html: markup }} />
        <span className="brand">Forecast Anything</span>
        <span className="record-kind">{KIND_LABEL[receipt.kind]}</span>
      </header>
      <h1 id="receipt-verdict" className="verdict">{receipt.verdict}</h1>
      {receipt.blocks.map((block, index) => <BlockView key={index} block={block} />)}
      <footer className="receipt-footer">
        <RecordId label={receipt.recordLabel} id={receipt.recordId} />
        <div className="actions">
          <button type="button" className="primary" onClick={onSave}>Save as image</button>
          <button type="button" className="ink" onClick={onCopy}>Copy image</button>
          {onOpenBrowser && <button type="button" className="quiet" onClick={onOpenBrowser}>Open in browser</button>}
        </div>
        <p className="status" role="status" aria-live="polite">{status ?? ""}</p>
        <p className="made-with">
          {MADE_WITH} · <a href={REPO_URL} target="_blank" rel="noreferrer">{REPO_LABEL}</a>
        </p>
      </footer>
    </article>
  );
}

function RecordId({ label, id }: { label: string; id: string }) {
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(id);
      setCopied("copied");
    } catch {
      setCopied("failed");
    }
  };
  return (
    <div className="record-id">
      <p>
        <span className="label">{label}</span> <code title={id}>{shortId(id)}</code>{" "}
        <button type="button" className="quiet" onClick={copy}>Copy full ID</button>
      </p>
      {copied === "copied" && <p className="hint">Copied.</p>}
      {copied === "failed" && <p className="hint">Copying is not available here. Full ID: <code className="full-id">{id}</code></p>}
    </div>
  );
}

function BlockView({ block }: { block: Block }) {
  switch (block.kind) {
    case "figures":
      return (
        <div className="figures">
          {block.items.map((item, index) => (
            <div className="figure" key={index}>
              <p className="figure-value">{item.value}</p>
              <p className="figure-label">{item.label}</p>
            </div>
          ))}
        </div>
      );
    case "section":
      return <h2 className="section-title">{block.title}</h2>;
    case "text":
      return block.tone === "limit" ? <aside className="limit"><p>{block.text}</p></aside> : <p className="body">{block.text}</p>;
    case "facts":
      return (
        <dl className="facts">
          {block.rows.map(row => (
            <div key={row.label}>
              <dt>{row.label}</dt>
              <dd>{row.value}</dd>
            </div>
          ))}
        </dl>
      );
    case "table":
      return <Table caption={block.caption} head={block.head} rows={block.rows} />;
    case "chart":
      return <ChartFigure caption={block.caption} chart={block.chart} empty={block.empty} />;
  }
}

function CaptionLine({ caption }: { caption: Caption }) {
  return (
    <figcaption>
      <span className="fig-label">{caption.label}</span> {caption.text}
    </figcaption>
  );
}

function Table({ caption, head, rows }: { caption: Caption; head: string[]; rows: string[][] }) {
  return (
    <figure className="table-figure">
      <CaptionLine caption={caption} />
      <div className="table-wrap">
        <table>
          <thead>
            <tr>{head.map(title => <th key={title} scope="col">{title}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {row.map((cell, index) => <td key={index} data-label={head[index]}>{cell}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}

function path(points: [number, number][], close = false): string {
  return points.map(([x, y], index) => `${index === 0 ? "M" : "L"}${x} ${y}`).join(" ") + (close ? " Z" : "");
}

function ChartFigure({ caption, chart, empty }: { caption: Caption; chart: ChartGeometry | null; empty: string }) {
  if (!chart) {
    return (
      <figure className="chart-figure">
        <CaptionLine caption={caption} />
        <p className="empty">{empty}</p>
      </figure>
    );
  }
  const { plot } = chart;
  return (
    <figure className="chart-figure">
      <CaptionLine caption={caption} />
      <div className="chart-scroll">
      <svg viewBox={`0 0 ${chart.width} ${chart.height}`} role="img" aria-label={caption.text}>
        {chart.yTicks.map((tick, index) => (
          <g key={`y${index}`}>
            <line className="grid" x1={plot.left} x2={plot.right} y1={tick.y} y2={tick.y} />
            <text className="tick" x={plot.left - 8} y={tick.y} textAnchor="end" dominantBaseline="middle">{tick.label}</text>
          </g>
        ))}
        {chart.xTicks.map((tick, index) => (
          <text key={`x${index}`} className="tick" x={tick.x} y={plot.bottom + 20} textAnchor={tick.anchor}>{tick.label}</text>
        ))}
        <path className="axis" d={`M${plot.left} ${plot.top} L${plot.left} ${plot.bottom} L${plot.right} ${plot.bottom}`} />
        {chart.bands.map((polygon, index) => <path key={`b${index}`} className="band" d={path(polygon, true)} />)}
        {chart.baselines.map((line, index) => <path key={`l${index}`} className="baseline" d={path(line)} />)}
        {chart.medians.map((line, index) => <path key={`m${index}`} className="median" d={path(line)} />)}
        {chart.actual.map(([x, y], index) => <circle key={`a${index}`} className="actual" cx={x} cy={y} r={3.2} />)}
        {chart.flagged.map(([x, y], index) => <circle key={`f${index}`} className="flagged" cx={x} cy={y} r={4.2} />)}
        {chart.cutoffX !== null && (
          <g>
            <line className="cutoff" x1={chart.cutoffX} x2={chart.cutoffX} y1={plot.top} y2={plot.bottom} />
            <circle className="cutoff-dot" cx={chart.cutoffX} cy={plot.top} r={3} />
            <text className="annot" x={chart.cutoffX + 6} y={plot.top + 12}>issued</text>
          </g>
        )}
      </svg>
      </div>
    </figure>
  );
}
