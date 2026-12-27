<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { show } from "../lib/toast.svelte";
  import { nav } from "../lib/nav.svelte";
  import Waiting from "../components/Waiting.svelte";
  const p = panel("sync");
  let busy = $state(false);
  let running = $derived(!!p.data && (p.data.driveRunning || p.data.driveTestRunning));

  $effect(() => {  // poll while a Drive job runs
    if (!running) return;
    const id = setInterval(() => p.reload(), 3000);
    return () => clearInterval(id);
  });

  function warnText(w: any): string {
    if (w.kind === "self") return w.hours == null ? t("sync.warnSelfNever") : t("sync.warnSelf", { h: w.hours });
    if (w.kind === "other") return t("sync.warnOther", { m: w.machine, h: w.hours ?? "?" });
    if (w.kind === "service") return t("sync.warnService");
    if (w.kind === "failing") return t("sync.warnFailing", { n: w.times, error: w.error });
    if (w.kind === "big") return t("sync.warnBig", { path: w.path });
    if (w.kind === "config") return t("sync.warnConfig");
    if (w.kind === "repo") return t("sync.warnRepo", { path: w.path });
    if (w.kind === "locked") return t("sync.warnLocked", { path: w.path });
    if (w.kind === "waiting") return t("sync.warnWaiting", { path: w.path });
    if (w.kind === "lost") return t("sync.warnLost", { n: w.paths.length, paths: w.paths.slice(0, 3).join(", ") + (w.paths.length > 3 ? " ..." : "") });
    if (w.kind !== "drive") return w.text;
    return w.failed ? t("sync.warnDriveFailed", { m: w.machine, time: w.time }) + (w.why ? " " + t(`sync.why.${w.why}`, { remote: w.remote }) : "")
                    : t("sync.warnDriveOld", { m: w.machine, time: w.time ?? t("never") });
  }

  async function syncNow() {  // a first sync of a big brain takes minutes; without a connection it waits here
    busy = true;
    const r = await p.send("now", {}, t("sync.now"));
    if (r?.queued) show(t("capture.queued"));
    else if (r?.result) show(t("sync.done", { pulled: r.result.pulled, pushed: r.result.pushed ? t("sync.pushedYes") : t("sync.pushedNo") }), "ok");
    busy = false;
  }
  async function act(action: string) {
    busy = true;
    try {
      p.data = await api.act("sync", action, {}, 600_000);
    } catch (e) { show(errorText(e), "error"); p.reload(); }
    busy = false;
  }
</script>

<Head title={t("panel.sync")} onRefresh={p.reload} />
<Waiting panels={["sync"]} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {@const d = p.data}
  {#if d.warnings?.length}
    <section class="card warnCard"><h2>{t("sync.warnings")}</h2>
      <ul class="list">{#each d.warnings as w}<li class="small">{warnText(w)}</li>{/each}</ul></section>
  {/if}
  {#if !d.enabled}
    <div class="card strong"><div class="label">{t("panel.sync")}</div><p>{t("sync.off")}</p><p class="muted small">{t("sync.offHint")}</p></div>
  {:else}
    <div class="grid">
      <div class="card strong">
        <div class="label">{t("sync.machine")}</div>
        <div class="big">{d.machine}</div>
        <div class="muted small">{t("sync.mode")}: {d.mode}{#if d.mode !== "manual"} ({t("sync.every", { n: Math.round(d.turnSeconds / 60) })}) · {t("sync.service")}: {d.serviceRunning ? t("sync.running") : t("sync.notRunning")}{/if}</div>
      </div>
      <div class="card"><div class="label">{t("sync.pending")}</div><div class="big">{d.pending ?? "?"}</div>
        <div class="muted small">{t("sync.behind")}: {d.behind ?? "?"}</div></div>
      <div class="card"><div class="label">{t("sync.lastGood")}</div><div class="big small2">{when(d.lastSync)}</div>
        <div class="muted small">{t("sync.lastPush")}: {when(d.lastPush)}</div></div>
    </div>
    <section class="card">
      <div class="row wrap"><h2 class="grow">{t("sync.others")}</h2><button class="btn" disabled={busy} onclick={syncNow}>{t("sync.now")}</button></div>
      {#if d.others?.length}
        <ul class="list">{#each d.others as o}
          <li class="row"><strong>{o.machine}</strong><span class="tag">{o.mode}</span>
            <span class="muted small grow">{t("sync.lastGood")}: {o.lastSyncTime || t("never")}</span>{#if o.stale}<span class="tag warn">{t("sync.old")}</span>{/if}</li>
        {/each}</ul>
      {:else}<p class="muted">{t("empty")}</p>{/if}
      <p class="path">{t("sync.remote")}: {d.remote}</p>
    </section>
    {#if d.conflicts.length}
      <section class="card warnCard"><h2>{t("sync.conflicts")}</h2><p class="muted small">{t("sync.conflictsHint")}</p>
        <ul class="list">{#each d.conflicts as c}<li><NoteLink path={c} /></li>{/each}</ul></section>
    {/if}
    {#if d.lastError}
      <section class="card warnCard"><h2>{t("sync.lastError")}</h2><p class="small">{d.lastError.time}: {d.lastError.message}</p></section>
    {/if}
  {/if}
  <section class="card">
    <h2>{t("sync.drive")}</h2>
    {#if !d.drive}
      {@const copies = (d.others ?? []).filter((o: any) => o.drive)}
      {#if copies.length}
        <ul class="list">{#each copies as o}
          <li class="small"><strong>{o.machine}</strong> · {t("sync.lastDrive")}: {o.drive.time}{#if !o.drive.ok} · <span class="tag error">{t("sync.failed")}</span>{/if}</li>
        {/each}</ul>
      {:else}<p class="muted">{t("sync.driveOff")}</p>{/if}
    {:else}
      <p class="path">{d.drive}</p>
      {#if d.lastDrive}<p class="small">{t("sync.lastDrive")}: {d.lastDrive.time}{#if d.lastDrive.ok} · {t("sync.copied", { copied: d.lastDrive.copied, deleted: d.lastDrive.deleted })}{:else} · <span class="tag error">{t("sync.failed")}</span> {d.lastDrive.message}{/if}</p>{/if}
      {#if d.lastDriveTest && !d.driveTestRunning}<p class="small">{d.lastDriveTest.time}: {t("sync.testResult", { copy: d.lastDriveTest.wouldChange.copy, delete: d.lastDriveTest.wouldChange.delete })}</p>{/if}
      {#if d.driveTestError && !d.driveTestRunning}<p class="small"><span class="tag error">{t("sync.failed")}</span> {d.driveTestError}</p>{/if}
      <div class="row wrap">
        <button class="btn ghost" disabled={busy || running || nav.offline} onclick={() => act("driveTest")}>{d.driveTestRunning ? t("sync.driveTesting") : t("sync.driveTest")}</button>
        <button class="btn" disabled={busy || running || nav.offline} onclick={() => act("driveNow")}>{d.driveRunning ? t("sync.driveRunning") : t("sync.driveNow")}</button>
      </div>
    {/if}
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .small2 { font-size: 1.05rem; }
  .warnCard { border-color: var(--c-warning); }
</style>
