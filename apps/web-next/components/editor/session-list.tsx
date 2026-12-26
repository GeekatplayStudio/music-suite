"use client";

import { AudioWaveform, Loader2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ActionButton } from "@/components/editor/controls";
import { editorApi } from "@/lib/editor/api";
import { type ProjectSummary } from "@/lib/editor/types";
import { useI18n } from "@/lib/i18n";

interface SessionListProps {
  projects: ProjectSummary[];
  /** "open": a row opens its session. "place": a row adds the incoming song to it. */
  mode: "open" | "place";
  /** The session the incoming song comes from: it is not deleted from here. */
  homeId?: string | null;
  /** The row being placed into ("new" for a new session), while it happens. */
  placing?: string | null;
  onPlace?: (id: string) => void;
  onDeleted: (ids: string[]) => void;
  onError: (message: string | null) => void;
}

function length(seconds: number): string {
  const whole = Math.round(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = String(whole % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

const rowTarget =
  "group flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-1.5 text-left hover:bg-slate-800 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-cyan-300 disabled:cursor-wait";
const chip =
  "inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-100 group-hover:bg-cyan-400 group-hover:text-slate-950";

/**
 * The Studio Editor's sessions: the whole row opens a session (or takes the incoming song),
 * the trash button deletes one, and the boxes select several to delete together.
 */
export function SessionList({ projects, mode, homeId = null, placing = null, onPlace, onDeleted, onError }: SessionListProps) {
  const { t, tp, locale } = useI18n();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [confirmMany, setConfirmMany] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const deletable = projects.filter((project) => project.id !== homeId);
  const chosen = deletable.filter((project) => selected.has(project.id)).map((project) => project.id);
  const allChosen = deletable.length > 0 && chosen.length === deletable.length;
  const busy = deleting || placing !== null;

  const toggle = (id: string, on: boolean) => {
    setConfirmMany(false);
    setSelected((current) => {
      const next = new Set(current);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  };

  const remove = async (ids: string[]) => {
    setDeleting(true);
    onError(null);
    const results = await Promise.allSettled(ids.map((id) => editorApi.deleteProject(id)));
    const gone = ids.filter((_, index) => results[index].status === "fulfilled");
    if (gone.length) onDeleted(gone);
    if (gone.length < ids.length) {
      // One session: the server's reason (for example its files are still in use).
      const reason = ids.length === 1 && results[0].status === "rejected" ? results[0].reason : null;
      onError(reason instanceof Error ? reason.message : t(ids.length === 1 ? "sessions.errors.delete" : "sessions.errors.deleteSome"));
    }
    setSelected((current) => new Set([...current].filter((id) => !gone.includes(id))));
    setConfirmId(null);
    setConfirmMany(false);
    setDeleting(false);
  };

  return (
    <div className="mt-3 space-y-2">
      {deletable.length ? (
        <div className="flex min-h-10 flex-wrap items-center gap-3 px-3 text-sm text-slate-300">
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              className="h-4 w-4 accent-cyan-400"
              checked={allChosen}
              disabled={busy}
              onChange={(event) => {
                setConfirmMany(false);
                setSelected(event.target.checked ? new Set(deletable.map((project) => project.id)) : new Set());
              }}
            />
            {chosen.length ? tp("sessions.selected", chosen.length) : t("sessions.selectAll")}
          </label>
          {chosen.length ? (
            confirmMany ? (
              <span role="alert" className="flex flex-wrap items-center gap-2">
                <span className="text-rose-200">{tp("sessions.confirmMany", chosen.length)}</span>
                <ActionButton variant="danger" disabled={busy} onClick={() => void remove(chosen)}>
                  {deleting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                  {t("common.delete")}
                </ActionButton>
                <ActionButton disabled={busy} onClick={() => setConfirmMany(false)}>
                  {t("common.keep")}
                </ActionButton>
              </span>
            ) : (
              <span className="flex items-center gap-2">
                <ActionButton variant="danger" disabled={busy} onClick={() => setConfirmMany(true)}>
                  <Trash2 className="h-4 w-4" /> {t("sessions.deleteSelected")}
                </ActionButton>
                <ActionButton disabled={busy} onClick={() => setSelected(new Set())}>
                  {t("sessions.clearSelection")}
                </ActionButton>
              </span>
            )
          ) : null}
        </div>
      ) : null}

      <ul className="space-y-2">
        {projects.map((project) => {
          const locked = project.id === homeId;
          const isChosen = selected.has(project.id) && !locked;
          const details = [
            project.tracks === undefined ? null : project.tracks ? tp("sessions.tracks", project.tracks) : t("sessions.noTracks"),
            project.seconds ? length(project.seconds) : null,
            t("sessions.edited", { date: new Date(project.updated_at).toLocaleString(locale) })
          ]
            .filter(Boolean)
            .join(" · ");
          const body = (
            <>
              <AudioWaveform className="h-5 w-5 shrink-0 text-cyan-300" aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold text-slate-100">{project.name}</span>
                <span className="block truncate text-xs text-slate-400">{details}</span>
              </span>
            </>
          );
          return (
            <li
              key={project.id}
              className={`flex items-center gap-2 rounded-xl border p-2 ${
                isChosen ? "border-cyan-300/60 bg-cyan-500/10" : "border-white/10 bg-slate-900/70"
              }`}
            >
              <input
                type="checkbox"
                className="ml-1 h-4 w-4 shrink-0 accent-cyan-400 disabled:opacity-30"
                aria-label={t("sessions.selectNamed", { name: project.name })}
                title={locked ? t("sessions.homeLocked") : undefined}
                checked={isChosen}
                disabled={locked || busy}
                onChange={(event) => toggle(project.id, event.target.checked)}
              />
              {mode === "open" ? (
                <Link href={`/editor?project=${project.id}`} className={rowTarget}>
                  {body}
                  <span className={chip}>{t("sessions.open")}</span>
                </Link>
              ) : (
                <button type="button" className={rowTarget} disabled={busy} onClick={() => onPlace?.(project.id)}>
                  {body}
                  <span className={chip}>
                    {placing === project.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                    {locked ? t("sessions.place.openHere") : t("sessions.place.addHere")}
                  </span>
                </button>
              )}
              {locked ? null : confirmId === project.id ? (
                <>
                  <ActionButton variant="danger" disabled={busy} onClick={() => void remove([project.id])}>
                    {t("common.delete")}
                  </ActionButton>
                  <ActionButton disabled={busy} onClick={() => setConfirmId(null)}>
                    {t("common.keep")}
                  </ActionButton>
                </>
              ) : (
                <button
                  type="button"
                  aria-label={t("sessions.deleteNamed", { name: project.name })}
                  title={t("sessions.deleteSession")}
                  disabled={busy}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-800 hover:text-rose-300 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-cyan-300 disabled:opacity-40"
                  onClick={() => setConfirmId(project.id)}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
