/* AutoAI Job Tracker — landing page behaviour.
   Three scripted demos (Apply, Answer, Track) that play while on screen, loop,
   can be paused, and show their finished state when motion is reduced. */
(() => {
  "use strict";

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  const easeOut = (t) => 1 - Math.pow(1 - t, 3);

  /* ------------------------------------------------------------ timeline
     Every demo step waits through `tl`. Aborting a run rejects the pending
     wait; instant mode skips all waits (used to render the finished state). */
  class Timeline {
    constructor(signal, instant = false) {
      this.signal = signal;
      this.instant = instant;
    }
    wait(ms) {
      if (this.signal.aborted) return Promise.reject(new DOMException("Aborted", "AbortError"));
      if (this.instant) return Promise.resolve();
      return new Promise((resolve, reject) => {
        const id = setTimeout(resolve, ms);
        this.signal.addEventListener("abort", () => {
          clearTimeout(id);
          reject(new DOMException("Aborted", "AbortError"));
        }, { once: true });
      });
    }
    count(node, from, to, ms, format = String) {
      if (this.instant || this.signal.aborted) {
        node.textContent = format(to);
        return Promise.resolve();
      }
      return new Promise((resolve) => {
        const start = performance.now();
        const frame = (now) => {
          if (this.signal.aborted) return resolve();
          const p = Math.min(1, (now - start) / ms);
          node.textContent = format(Math.round(from + (to - from) * easeOut(p)));
          if (p < 1) requestAnimationFrame(frame);
          else resolve();
        };
        requestAnimationFrame(frame);
      });
    }
    async type(node, text, perChar = 70) {
      for (let i = 1; i <= text.length; i++) {
        node.textContent = text.slice(0, i);
        await this.wait(perChar + Math.random() * 40);
      }
    }
  }

  /* ------------------------------------------------------------ cursor helper */
  function pointAt(stage, cursor, target, dx = 0.5, dy = 0.55) {
    const s = stage.getBoundingClientRect();
    const t = target.getBoundingClientRect();
    const x = t.left - s.left + t.width * dx;
    const y = t.top - s.top + t.height * dy;
    cursor.style.transform = `translate(${x}px, ${y}px)`;
    return { x, y };
  }
  async function click(tl, stage, cursor, at) {
    cursor.classList.add("press");
    if (!tl.instant) {
      const ring = make("span", "ripple");
      ring.style.left = `${at.x}px`;
      ring.style.top = `${at.y}px`;
      ring.style.transform = "translate(-50%, -50%)";
      stage.appendChild(ring);
      setTimeout(() => ring.remove(), 700);
    }
    await tl.wait(140);
    cursor.classList.remove("press");
  }

  /* ============================================================ 01 Apply */
  const APPLY_JOBS = [
    { co: "Tidepool Tech", role: "Software Engineer II", src: "naukri", q: 2, out: "ok" },
    { co: "Lumen Pay", role: "Backend Engineer", src: "linkedin", q: 4, out: "ok" },
    { co: "Riverstone Data", role: "Software Engineer — Data", src: "instahyre", q: 0, out: "ok" },
    { co: "Halcyon Cloud", role: "SDE 2 — Infrastructure", src: "linkedin", q: 0, out: "warn" },
    { co: "Pinecone Works", role: "Python Developer", src: "naukri", q: 3, out: "ok" },
    { co: "Kestrel AI", role: "Golang Engineer", src: "linkedin", q: 6, out: "ok" },
  ];
  const APPLY_FF_ROWS = [
    { co: "Saffron Foods", role: "Backend Developer (Django)", out: "ok" },
    { co: "Fernway", role: "Platform Engineer", out: "ok" },
    { co: "Quanta Health", role: "API Engineer", out: "warn" },
    { co: "Copperleaf", role: "Full Stack Engineer", out: "ok" },
    { co: "Orbitly", role: "Python Developer", out: "ok" },
  ];
  const APPLY_TOTAL = { applied: 27, portal: 4 };
  const MINUTES_PER_APPLICATION = 6;
  const SOURCE_COLOR = { naukri: "var(--cloth-naukri)", instahyre: "var(--cloth-instahyre)", linkedin: "var(--cloth-linkedin)" };
  const SOURCE_LABEL = { naukri: "Naukri", instahyre: "Instahyre", linkedin: "LinkedIn" };

  function formatMinutes(min) {
    if (min < 60) return `${min} min`;
    return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")} m`;
  }

  const applyDemo = {
    init(stage) {
      this.stage = stage;
      this.cursor = $(".cursor", stage);
      this.cards = $(".ap-cards", stage);
      this.rows = $(".ap-rows", stage);
      this.bots = $$(".ap-bot", stage);
      this.live = $(".ap-live", stage);
      this.ff = $(".ap-ff", stage);
      this.applied = $(".ap-applied", stage);
      this.portal = $(".ap-portal", stage);
      this.time = $(".ap-time", stage);
    },
    reset() {
      this.cards.replaceChildren();
      this.rows.replaceChildren();
      this.bots.forEach((b) => { b.classList.remove("running", "done"); $(".ap-state", b).textContent = "Ready"; $(".ap-start", b).textContent = "Start"; });
      this.live.classList.remove("on");
      this.ff.classList.remove("on");
      this.cursor.classList.remove("on", "press");
      this.applied.textContent = "0";
      this.portal.textContent = "0";
      this.time.textContent = "0 min";
      this.counts = { applied: 0, portal: 0, minutes: 0 };
    },
    addRow(job, tl) {
      const li = make("li");
      if (tl.instant) li.style.animation = "none";
      li.append(make("span", `dot ${job.out}`), make("b", null, `${job.co} — ${job.role}`), make("small", null, job.out === "ok" ? "Applied" : "Portal"));
      this.rows.prepend(li);
      while (this.rows.children.length > 7) this.rows.lastElementChild.remove();
    },
    async bump(job, tl) {
      const c = this.counts;
      const key = job.out === "ok" ? "applied" : "portal";
      const node = key === "applied" ? this.applied : this.portal;
      const before = c[key];
      c[key] += 1;
      c.minutes += MINUTES_PER_APPLICATION;
      this.addRow(job, tl);
      await Promise.all([
        tl.count(node, before, c[key], 400),
        tl.count(this.time, c.minutes - MINUTES_PER_APPLICATION, c.minutes, 500, formatMinutes),
      ]);
    },
    async run(tl) {
      const { stage, cursor } = this;
      // Cursor presses Start on each bot.
      if (!tl.instant) {
        cursor.style.transition = "none";
        cursor.style.transform = `translate(${stage.clientWidth * 0.45}px, ${stage.clientHeight * 0.9}px)`;
        cursor.getBoundingClientRect();
        cursor.style.transition = "";
        cursor.classList.add("on");
        await tl.wait(350);
      }
      for (const bot of this.bots) {
        const btn = $(".ap-start", bot);
        const target = btn.offsetParent ? btn : bot; // Start is hidden on small screens
        const at = pointAt(stage, cursor, target);
        await tl.wait(bot === this.bots[0] ? 800 : 520);
        await click(tl, stage, cursor, at);
        bot.classList.add("running");
        $(".ap-state", bot).textContent = "Running";
        btn.textContent = "Stop";
        await tl.wait(160);
      }
      cursor.classList.remove("on");
      this.live.classList.add("on");
      await tl.wait(500);

      // Jobs stream in, get worked on and stamped, then land in the ledger.
      for (const job of APPLY_JOBS) {
        const card = make("div", "job enter");
        card.style.setProperty("--c", SOURCE_COLOR[job.src]);
        const top = make("div", "job-top");
        top.append(make("span", "job-co", job.co), make("span", "job-src", SOURCE_LABEL[job.src]));
        const status = make("div", "job-status");
        const text = make("span", null, "Reading job…");
        const bar = make("span", "job-bar");
        const fill = make("i");
        bar.append(fill);
        status.append(text, bar);
        const stamp = make("span", `stamp ${job.out}`, job.out === "ok" ? "Applied ✓" : "Saved · portal");
        card.append(top, make("div", "job-role", job.role), status, stamp);
        this.cards.prepend(card);
        card.getBoundingClientRect();
        card.classList.remove("enter");
        if (this.cards.children.length > 3) {
          const old = this.cards.lastElementChild;
          old.classList.add("leave");
          setTimeout(() => old.remove(), tl.instant ? 0 : 550);
          if (tl.instant) old.remove();
        }
        await tl.wait(320);
        fill.style.width = "45%";
        await tl.wait(380);
        text.textContent = job.out === "warn" ? "Company-site apply · saving link" : job.q ? `Answering ${job.q} questions` : "Applying";
        fill.style.width = "100%";
        await tl.wait(750);
        status.style.visibility = "hidden";
        stamp.classList.add("on");
        await tl.wait(260);
        await this.bump(job, tl);
        await tl.wait(220);
      }

      // Fast-forward to the end of the run.
      this.ff.classList.add("on");
      await tl.wait(500);
      for (const row of APPLY_FF_ROWS) {
        this.addRow(row, tl);
        await tl.wait(170);
      }
      const done = APPLY_JOBS.length;
      const total = APPLY_TOTAL.applied + APPLY_TOTAL.portal;
      await Promise.all([
        tl.count(this.applied, this.counts.applied, APPLY_TOTAL.applied, 1800),
        tl.count(this.portal, this.counts.portal, APPLY_TOTAL.portal, 1800),
        tl.count(this.time, done * MINUTES_PER_APPLICATION, total * MINUTES_PER_APPLICATION, 1900, formatMinutes),
      ]);
      this.ff.classList.remove("on");
      this.live.classList.remove("on");
      this.bots.forEach((b) => { b.classList.remove("running"); b.classList.add("done"); $(".ap-state", b).textContent = "Done"; $(".ap-start", b).textContent = "Start"; });
    },
  };

  /* ============================================================ 02 Answer */
  const ANSWERS = [
    { k: "py", kind: "text", value: "2.5", source: "resume" },
    { k: "kafka", kind: "radio", value: "Yes", source: "resume" },
    { k: "notice", kind: "select", value: "30 days", source: "memory" },
    { k: "ctc", kind: "text", value: "18", source: "memory" },
  ];

  const answerDemo = {
    init(stage) {
      this.stage = stage;
      this.lines = $$(".an-line", stage);
      this.qs = $$(".an-q", stage);
      this.count = $(".an-count", stage);
      this.submit = $(".an-submit", stage);
      this.sent = $(".an-sent", stage);
    },
    reset() {
      this.lines.forEach((l) => l.classList.remove("lit"));
      this.qs.forEach((q) => {
        q.classList.remove("active", "typing");
        const src = $(".an-src", q);
        src.className = "an-src";
        src.textContent = "";
        $$(".radio", q).forEach((r) => r.classList.remove("on"));
        const val = $(".an-val", q);
        if (val) {
          if (q.dataset.k === "notice") { val.textContent = "Select an option"; val.classList.add("an-placeholder"); }
          else val.textContent = "";
        }
      });
      this.count.textContent = "0";
      this.submit.classList.remove("ready", "press");
      this.sent.classList.remove("on");
    },
    async run(tl) {
      for (const [i, a] of ANSWERS.entries()) {
        const q = this.qs.find((n) => n.dataset.k === a.k);
        const line = this.lines.find((n) => n.dataset.k === a.k);
        const src = $(".an-src", q);
        q.classList.add("active");
        src.textContent = a.source === "resume" ? "Reading resume" : "Checking saved answers";
        src.className = "an-src think on";
        await tl.wait(a.source === "resume" ? 900 : 450);
        line.classList.add("lit");
        await tl.wait(500);
        if (a.kind === "text") {
          q.classList.add("typing");
          await tl.type($(".an-val", q), a.value, a.source === "resume" ? 110 : 60);
          q.classList.remove("typing");
        } else if (a.kind === "radio") {
          $$(".radio", q).find((r) => r.dataset.v === a.value).classList.add("on");
        } else {
          const val = $(".an-val", q);
          val.classList.remove("an-placeholder");
          val.textContent = a.value;
        }
        src.textContent = a.source === "resume" ? "From your resume" : "Saved answer · instant";
        src.className = `an-src ${a.source} on`;
        this.count.textContent = String(i + 1);
        await tl.wait(650);
        q.classList.remove("active");
        line.classList.remove("lit");
        await tl.wait(150);
      }
      this.submit.classList.add("ready");
      await tl.wait(600);
      this.submit.classList.add("press");
      await tl.wait(160);
      this.submit.classList.remove("press");
      await tl.wait(250);
      this.sent.classList.add("on");
      if (tl.instant) { // the finished state shows the filled form, not the overlay
        this.sent.classList.remove("on");
      }
    },
  };

  /* ============================================================ 03 Track
     December 2026 from the sample profile: [applied, needs portal] per day 1–20. */
  const DECEMBER = [
    [4, 0], [4, 2], [2, 0], [5, 1], [1, 0], [0, 2], [0, 3], [2, 1], [2, 0], [3, 0],
    [5, 1], [0, 0], [2, 0], [3, 0], [3, 1], [3, 0], [5, 0], [0, 1], [2, 0], [7, 2],
  ];
  const FIRST_WEEKDAY = 2; // 1 Dec 2026 is a Tuesday; Sunday-first grid like the dashboard
  const DAYS_IN_MONTH = 31;
  const TODAY = 20;
  const MAX_DAY = 7;
  const BAR_AREA = 58; // % of a day cell the bars may fill, so the date stays readable

  const trackDemo = {
    init(stage) {
      this.stage = stage;
      this.grid = $(".tr-grid", stage);
      this.total = $(".tr-total b", stage);
      this.toast = $(".tr-toast", stage);
      this.digest = $(".tr-digest", stage);
      this.stats = $$(".tr-dg-stats b", stage);
      this.rows = $$(".tr-dg-row", stage);
      this.opens = $$(".tr-open", stage);
      this.csv = $(".tr-dg-csv", stage);
      this.days = [];
      for (let i = 0; i < FIRST_WEEKDAY; i++) this.grid.append(make("div", "day out", String(30 - FIRST_WEEKDAY + 1 + i)));
      for (let d = 1; d <= DAYS_IN_MONTH; d++) {
        const cell = make("div", "day");
        cell.append(make("span", "fill"), make("span", "pfill"), make("span", "n", String(d)), make("span", "c"));
        this.grid.append(cell);
        this.days.push(cell);
      }
      const trailing = (7 - ((FIRST_WEEKDAY + DAYS_IN_MONTH) % 7)) % 7;
      for (let i = 1; i <= trailing; i++) this.grid.append(make("div", "day out", String(i)));
    },
    reset() {
      this.days.forEach((cell) => {
        cell.classList.remove("lit", "today", "sweep");
        $(".fill", cell).style.height = "0";
        const p = $(".pfill", cell);
        p.style.height = "0";
        p.style.bottom = "0";
        $(".c", cell).textContent = "";
      });
      this.total.textContent = "0";
      this.toast.classList.remove("on", "off");
      this.digest.classList.remove("on");
      this.stats.forEach((s) => { s.textContent = "0"; });
      this.rows.forEach((r) => r.classList.remove("on"));
      this.opens.forEach((o) => o.classList.remove("glow"));
      this.csv.classList.remove("on");
    },
    async run(tl) {
      let total = 0;
      for (const [i, [applied, portal]] of DECEMBER.entries()) {
        const cell = this.days[i];
        cell.classList.add("sweep");
        const a = (applied / MAX_DAY) * BAR_AREA * (applied + portal > MAX_DAY ? MAX_DAY / (applied + portal) : 1);
        const p = (portal / MAX_DAY) * BAR_AREA * (applied + portal > MAX_DAY ? MAX_DAY / (applied + portal) : 1);
        $(".fill", cell).style.height = `${a}%`;
        const pf = $(".pfill", cell);
        pf.style.bottom = `${a}%`;
        pf.style.height = `${p}%`;
        if (applied) $(".c", cell).textContent = String(applied);
        cell.classList.add("lit");
        const before = total;
        total += applied;
        tl.count(this.total, before, total, 220);
        await tl.wait(230);
        cell.classList.remove("sweep");
      }
      this.days[TODAY - 1].classList.add("today");
      await tl.wait(700);

      this.toast.classList.add("on");
      await tl.wait(1700);
      this.toast.classList.add("off");
      this.digest.classList.add("on");
      await tl.wait(450);
      await Promise.all([
        tl.count(this.stats[0], 0, 7, 900),
        tl.count(this.stats[1], 0, 2, 900),
        tl.count(this.stats[2], 0, 0, 900),
      ]);
      for (const row of this.rows) {
        row.classList.add("on");
        await tl.wait(320);
      }
      this.csv.classList.add("on");
      await tl.wait(500);
      this.opens[0].classList.add("glow");
      if (tl.instant) this.opens[0].classList.remove("glow");
      await tl.wait(1200);
      this.opens[0].classList.remove("glow");
    },
  };

  /* ------------------------------------------------------------ player */
  class Player {
    constructor(article, demo) {
      this.article = article;
      this.stage = $(".stage", article);
      this.toggle = $(".demo-toggle", article);
      this.demo = demo;
      this.visible = false;
      this.paused = reduceMotion;
      this.controller = null;
      demo.init(this.stage);
      demo.reset();
      if (reduceMotion) this.showFinal();
      this.syncButton();
      this.toggle.addEventListener("click", () => {
        this.paused = !this.paused;
        this.syncButton();
        if (this.paused) this.stop();
        else this.start();
      });
    }
    syncButton() {
      this.toggle.textContent = this.paused ? "Play animation" : "Pause animation";
      this.toggle.setAttribute("aria-pressed", String(this.paused));
    }
    showFinal() {
      this.demo.reset();
      this.stage.classList.add("instant");
      const tl = new Timeline(new AbortController().signal, true);
      this.demo.run(tl).finally(() => {
        requestAnimationFrame(() => this.stage.classList.remove("instant"));
      });
    }
    setVisible(visible) {
      this.visible = visible;
      if (visible) this.start();
      else this.stop();
    }
    start() {
      if (this.controller || this.paused || !this.visible) return;
      const controller = new AbortController();
      this.controller = controller;
      this.loop(controller.signal).finally(() => {
        if (this.controller === controller) this.controller = null;
      });
    }
    stop() {
      if (this.controller) {
        this.controller.abort();
        this.controller = null;
      }
    }
    async loop(signal) {
      const tl = new Timeline(signal);
      try {
        for (;;) {
          this.demo.reset();
          await tl.wait(450);
          await this.demo.run(tl);
          await tl.wait(3600);
        }
      } catch (err) {
        if (err.name !== "AbortError") console.error(err);
      }
    }
  }

  const DEMOS = { apply: applyDemo, answer: answerDemo, track: trackDemo };
  const players = $$(".demo[data-demo]").map((article) => new Player(article, DEMOS[article.dataset.demo]));
  const seen = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      const player = players.find((p) => p.stage === entry.target);
      if (player) player.setVisible(entry.isIntersecting);
    }
  }, { threshold: 0.35 });
  players.forEach((p) => seen.observe(p.stage));
  document.addEventListener("visibilitychange", () => {
    players.forEach((p) => (document.hidden ? p.stop() : p.visible && p.start()));
  });

  /* ------------------------------------------------------------ reveal on scroll */
  const reveals = $$(".reveal");
  if (reduceMotion) {
    reveals.forEach((n) => n.classList.add("is-in"));
  } else {
    const revealer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-in");
          revealer.unobserve(entry.target);
        }
      }
    }, { threshold: 0, rootMargin: "0px 0px -6% 0px" });
    reveals.forEach((n) => {
      // The hero animates in on load; everything else as it scrolls into view.
      if (n.closest(".hero")) requestAnimationFrame(() => requestAnimationFrame(() => n.classList.add("is-in")));
      else revealer.observe(n);
    });
  }

  /* ------------------------------------------------------------ screens tabs */
  const SHOT_CAPTIONS = {
    control: "Start, stop and watch every bot, with a live log and a setup checklist for each one.",
    apps: "Every application with its source, match score, recruiter contact and status.",
    cal: "A calendar of what was applied, what needs the portal, and what failed, day by day.",
    qa: "Every recruiter question the AI answered, so you can review it.",
    mail: "A digest email after each run, with a CSV of everything.",
    settings: "Accounts, limits and options. Passwords are saved but never shown again.",
    dark: "A dark theme for late-night job hunting.",
  };
  const tabs = $$(".tabs [role=tab]");
  const panel = $("#panel-shots");
  const shots = $$(".shot-viewport img");
  const caption = $(".shot-caption");
  const fullSize = $(".shot-full");
  function selectTab(tab, focus = false) {
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
    });
    shots.forEach((img) => img.classList.toggle("is-active", img.dataset.shot === tab.dataset.shot));
    caption.textContent = SHOT_CAPTIONS[tab.dataset.shot];
    const active = shots.find((img) => img.dataset.shot === tab.dataset.shot);
    if (active) fullSize.href = active.getAttribute("src");
    tab.scrollIntoView({ block: "nearest", inline: "nearest", behavior: reduceMotion ? "auto" : "smooth" });
    panel.setAttribute("aria-labelledby", tab.id);
    if (focus) tab.focus();
  }
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (e) => {
      const keys = { ArrowRight: 1, ArrowLeft: -1 };
      if (e.key in keys) {
        e.preventDefault();
        selectTab(tabs[(i + keys[e.key] + tabs.length) % tabs.length], true);
      } else if (e.key === "Home" || e.key === "End") {
        e.preventDefault();
        selectTab(tabs[e.key === "Home" ? 0 : tabs.length - 1], true);
      }
    });
  });

  /* ------------------------------------------------------------ mobile menu */
  const menuBtn = $(".menu-btn");
  const mobileNav = $("#mobile-nav");
  function setMenu(open) {
    menuBtn.setAttribute("aria-expanded", String(open));
    menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    mobileNav.hidden = !open;
  }
  menuBtn.addEventListener("click", () => setMenu(menuBtn.getAttribute("aria-expanded") !== "true"));
  $$("a", mobileNav).forEach((a) => a.addEventListener("click", () => setMenu(false)));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !mobileNav.hidden) { setMenu(false); menuBtn.focus(); }
  });
  window.matchMedia("(min-width: 761px)").addEventListener("change", (e) => { if (e.matches) setMenu(false); });

  /* ------------------------------------------------------------ copy buttons */
  $$(".copy").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = $(`#${btn.dataset.copy}`).innerText.trim();
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "Copied";
      } catch {
        btn.textContent = "Select & copy";
      }
      setTimeout(() => { btn.textContent = "Copy"; }, 1800);
    });
  });
})();
