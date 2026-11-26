import { Card, Empty } from "@/components/ui";
import { dateTime, words } from "@/lib/format";
import type { Row } from "@/types";

export default function History({ entries }: { entries: Row[] }) {
  return (
    <Card title="Audit history">
      {!entries?.length ? <Empty /> : (
        <ol className="space-y-2 text-sm">
          {entries.map((e) => (
            <li key={e.id}>
              <span className="font-semibold">{words(e.action)}</span> by {e.user ?? "system"} · {dateTime(e.created_at)}
              {(e.old_values || e.new_values) && (
                <details className="text-xs text-slate-600">
                  <summary className="cursor-pointer">Values</summary>
                  <pre className="overflow-x-auto whitespace-pre-wrap">{JSON.stringify({ before: e.old_values, after: e.new_values }, null, 1)}</pre>
                </details>
              )}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
