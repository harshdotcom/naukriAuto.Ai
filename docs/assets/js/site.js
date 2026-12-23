/* AutoAI Job Tracker — landing page behaviour.
   Three scripted demos (Apply, Answer, Track) that play while on screen, loop,
   can be paused, and show their finished state when motion is reduced; plus the
   ASCII field, dithered frames, letter-resolve headings, step-card stack,
   screens accordion and FAQ cards. */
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
  const reveals = $$(".reveal, .layers, .fcard, .blur-in");
  const revealNow = (n) => n.classList.add("is-in");
  if (reduceMotion) {
    reveals.forEach(revealNow);
  } else {
    const revealer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          revealNow(entry.target);
          revealer.unobserve(entry.target);
        }
      }
    }, { threshold: 0.15, rootMargin: "0px 0px -8% 0px" });
    reveals.forEach((n) => {
      // The hero animates in on load; everything else as it scrolls into view.
      if (n.closest(".hero")) requestAnimationFrame(() => requestAnimationFrame(() => revealNow(n)));
      else revealer.observe(n);
    });
  }

  /* ------------------------------------------------------------ headings that resolve letter by letter
     Each heading keeps its text for assistive tech (aria-label); the per-letter spans are decorative. */
  $$(".blur-in").forEach((h) => {
    const text = h.textContent.trim().replace(/\s+/g, " ");
    h.setAttribute("aria-label", text);
    const frag = document.createDocumentFragment();
    let i = 0;
    text.split(" ").forEach((word, wi, words) => {
      const w = make("span", "w");
      w.setAttribute("aria-hidden", "true");
      for (const ch of word) {
        const c = make("span", "ch", ch);
        // Mostly left-to-right with a little scatter, like a signal resolving.
        c.style.setProperty("--d", `${(i * 0.028 + Math.random() * 0.35).toFixed(3)}s`);
        w.append(c);
        i++;
      }
      frag.append(w);
      if (wi < words.length - 1) frag.append(document.createTextNode(" "));
    });
    h.replaceChildren(frag);
  });

  /* ------------------------------------------------------------ ASCII field (hero + CTA)
     A grid of characters whose density follows slowly drifting glow blobs. */
  const GLYPHS = "·:;=+x*#%$&@8";
  function asciiField(canvas, { soft = false } = {}) {
    const ctx = canvas.getContext("2d");
    const cell = 14;
    let w = 0, h = 0, cols = 0, rows = 0, dpr = 1, raf = 0, running = false, last = 0;
    const seeds = Array.from({ length: cols * rows || 4096 }, () => Math.random());
    const blobs = soft
      ? [{ x: 0.5, y: 0.5, r: 0.42, sx: 0.07, sy: 0.05, c: [139, 108, 255] }, { x: 0.3, y: 0.6, r: 0.25, sx: 0.05, sy: 0.08, c: [240, 131, 75] }]
      : [
          { x: 0.72, y: 0.26, r: 0.36, sx: 0.05, sy: 0.04, c: [139, 108, 255] },
          { x: 0.55, y: 0.62, r: 0.42, sx: 0.04, sy: 0.06, c: [118, 86, 240] },
          { x: 0.12, y: 0.88, r: 0.22, sx: 0.06, sy: 0.03, c: [200, 90, 150] },
          { x: 0.95, y: 0.7, r: 0.25, sx: 0.03, sy: 0.05, c: [150, 120, 255] },
        ];
    function resize() {
      const r = canvas.getBoundingClientRect();
      dpr = Math.min(2, window.devicePixelRatio || 1);
      w = r.width; h = r.height;
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      cols = Math.ceil(w / cell); rows = Math.ceil(h / cell);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.font = `500 11px "Geist Mono", ui-monospace, monospace`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      draw(performance.now());
    }
    function draw(now) {
      const t = now / 1000;
      ctx.clearRect(0, 0, w, h);
      const pos = blobs.map((b) => ({
        x: (b.x + Math.sin(t * b.sx * 6.28 + b.r * 9) * 0.08) * w,
        y: (b.y + Math.cos(t * b.sy * 6.28 + b.r * 5) * 0.08) * h,
        r2: Math.pow(b.r * Math.max(w, h), 2), c: b.c,
      }));
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < cols; x++) {
          const px = x * cell + cell / 2, py = y * cell + cell / 2;
          let v = 0, cr = 0, cg = 0, cb = 0;
          for (const b of pos) {
            const dx = px - b.x, dy = py - b.y;
            const k = Math.exp(-(dx * dx + dy * dy) / b.r2 * 2.2);
            v += k; cr += b.c[0] * k; cg += b.c[1] * k; cb += b.c[2] * k;
          }
          const seed = seeds[(y * 131 + x * 17) % seeds.length];
          // a faint drifting wave so the field never looks static
          const wave = 0.5 + 0.5 * Math.sin(x * 0.18 + y * 0.11 + t * 0.9 + seed * 6.28);
          const glow = Math.min(1, v * 0.6);
          // background: a sparse, dim field; glow: denser, brighter, coloured glyphs
          if (glow < 0.12 && seed > 0.18 + wave * 0.5) continue;
          const level = Math.min(1, glow + wave * 0.08);
          const gi = Math.min(GLYPHS.length - 1, Math.floor(level * (GLYPHS.length - 1) * 0.95 + seed * 2.5));
          const ch = GLYPHS[gi];
          const n = v > 0.001 ? 1 / v : 0;
          const r = v > 0.04 ? cr * n : 150, g = v > 0.04 ? cg * n : 150, bl = v > 0.04 ? cb * n : 170;
          const alpha = glow < 0.12 ? 0.1 + wave * 0.08 : Math.min(0.7, 0.08 + Math.pow(glow, 1.6) * 0.75);
          ctx.fillStyle = `rgba(${r | 0},${g | 0},${bl | 0},${alpha.toFixed(3)})`;
          ctx.fillText(ch, px, py);
        }
      }
    }
    function frame(now) {
      if (!running) return;
      if (now - last > 66) { last = now; draw(now); } // ~15 fps is plenty for a slow drift
      raf = requestAnimationFrame(frame);
    }
    function setRunning(on) {
      if (reduceMotion) on = false;
      if (on === running) return;
      running = on;
      if (on) raf = requestAnimationFrame(frame); else cancelAnimationFrame(raf);
    }
    new ResizeObserver(resize).observe(canvas);
    new IntersectionObserver(([e]) => setRunning(e.isIntersecting && !document.hidden)).observe(canvas);
    document.addEventListener("visibilitychange", () => { if (document.hidden) setRunning(false); });
    if (document.fonts) document.fonts.ready.then(resize);
    return { setRunning };
  }
  $$("canvas.ascii").forEach((c) => asciiField(c, { soft: c.classList.contains("ascii-soft") }));

  /* ------------------------------------------------------------ dithered pixel frames
     Ordered (Bayer) dithering of a violet→orange glow into small coloured squares. */
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => (v + 0.5) / 16);
  function paintDither(canvas) {
    const r = canvas.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const px = 5; // one dither cell on screen
    const cols = Math.ceil(r.width / px), rows = Math.ceil(r.height / px);
    // Each cell is drawn as a 2×2 coloured square plus a 1px dark gap, then scaled up crisply by CSS.
    const W = cols * 3, H = rows * 3;
    canvas.width = W; canvas.height = H;
    const ctx = canvas.getContext("2d");
    const img = ctx.createImageData(W, H);
    const put = (x, y, rgb) => {
      for (let dy = 0; dy < 3; dy++) for (let dx = 0; dx < 3; dx++) {
        const k = ((y * 3 + dy) * W + (x * 3 + dx)) * 4;
        const gap = dx === 2 || dy === 2;
        img.data[k] = gap ? 5 : rgb[0]; img.data[k + 1] = gap ? 4 : rgb[1]; img.data[k + 2] = gap ? 9 : rgb[2]; img.data[k + 3] = 255;
      }
    };
    const violet = [139, 108, 255], orange = [240, 131, 75], blue = [70, 90, 220];
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        const u = x / cols, v = y / rows;
        // edge-weighted: bright at the border, dark toward the window in the middle
        const edge = Math.max(Math.abs(u - 0.5) * 2, Math.abs(v - 0.5) * 2);
        // brighter toward the outer edge and the lower-right corner, with a little grain
        const corner = Math.max(0, (u + v) / 2 - 0.55) * 0.9;
        const glow = Math.pow(edge, 3) * 0.72 + corner + 0.03 + Math.random() * 0.1;
        const tOrange = Math.min(1, Math.max(0, (v * 0.9 + u * 0.35) - 0.45) * 1.6);
        const tBlue = Math.max(0, 0.45 - v) * 0.8;
        const c = violet.map((vv, i) => vv * (1 - tOrange) + orange[i] * tOrange).map((vv, i) => vv * (1 - tBlue) + blue[i] * tBlue);
        const on = glow > BAYER[(y % 4) * 4 + (x % 4)];
        const dim = on ? 0.3 + 0.55 * Math.min(1, glow) : 0.06 + Math.random() * 0.05;
        put(x, y, c.map((vv) => vv * dim));
      }
    }
    ctx.putImageData(img, 0, 0);
  }
  const ditherRO = new ResizeObserver((entries) => entries.forEach((e) => paintDither(e.target)));
  $$("canvas.dither").forEach((c) => ditherRO.observe(c));

  /* ------------------------------------------------------------ setup: stacked step cards */
  $$("[data-stack]").forEach((root) => {
    const cards = $$(".step-card", root);
    const count = $(".stack-count b", root);
    let front = 0, timer = 0, inView = false, hovered = false;
    function layout() {
      cards.forEach((card, i) => {
        const pos = (i - front + cards.length) % cards.length;
        card.dataset.pos = String(pos);
        card.setAttribute("aria-hidden", String(pos !== 0 && window.innerWidth > 760));
      });
      count.textContent = String(front + 1).padStart(2, "0");
    }
    function go(dir) { front = (front + dir + cards.length) % cards.length; layout(); }
    function tick() {
      clearTimeout(timer);
      if (reduceMotion || !inView || hovered) return;
      timer = setTimeout(() => { go(1); tick(); }, 3400);
    }
    $$(".stack-btn", root).forEach((b) => b.addEventListener("click", () => { go(Number(b.dataset.dir)); tick(); }));
    root.addEventListener("mouseenter", () => { hovered = true; clearTimeout(timer); });
    root.addEventListener("mouseleave", () => { hovered = false; tick(); });
    root.addEventListener("focusin", () => { hovered = true; clearTimeout(timer); });
    root.addEventListener("focusout", () => { hovered = false; tick(); });
    new IntersectionObserver(([e]) => { inView = e.isIntersecting; tick(); }, { threshold: 0.4 }).observe(root);
    layout();
  });

  /* ------------------------------------------------------------ screens accordion */
  const accItems = $$(".acc-item");
  const shots = $$(".shot-viewport img");
  const shotCount = $(".shot-count");
  const fullSize = $(".shot-full");
  function openAcc(item) {
    accItems.forEach((it, i) => {
      const on = it === item;
      it.classList.toggle("is-open", on);
      $(".acc-head", it).setAttribute("aria-expanded", String(on));
      $(".acc-body", it).hidden = !on;
      if (on && shotCount) shotCount.textContent = `${String(i + 1).padStart(2, "0")} / ${String(accItems.length).padStart(2, "0")}`;
    });
    shots.forEach((img) => img.classList.toggle("is-active", img.dataset.shot === item.dataset.shot));
    const active = shots.find((img) => img.dataset.shot === item.dataset.shot);
    if (active && fullSize) fullSize.href = active.getAttribute("src");
  }
  accItems.forEach((item) => $(".acc-head", item).addEventListener("click", () => openAcc(item)));

  /* ------------------------------------------------------------ FAQ cards */
  $$(".qcard").forEach((card) => {
    const btn = $(".qa-btn", card);
    const body = $(".qa-body", card);
    btn.addEventListener("click", () => {
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", String(open));
      btn.firstChild.textContent = open ? "Hide answer" : "Show answer";
      body.hidden = !open;
      card.classList.toggle("is-open", open);
    });
  });

  /* ------------------------------------------------------------ GitHub stars (live)
     Real counts from GitHub's public API, cached for an hour. Nothing is shown until a
     real number is known, so the page never displays a stale or made-up count. */
  (async () => {
    const REPO = "harshdotcom/naukriAuto.Ai";
    const KEY = "autoai-gh-stats";
    const TTL = 60 * 60 * 1000;
    const fmt = (n) => (n < 1000 ? String(n) : n < 10000 ? `${(Math.floor(n / 100) / 10).toString()}k` : `${Math.floor(n / 1000)}k`);
    function render(stats, fresh) {
      $$('[data-gh="stars"]').forEach((el) => {
        el.textContent = fmt(stats.stars);
        el.title = `${stats.stars.toLocaleString("en-IN")} GitHub stars`;
        el.hidden = false;
        if (fresh && !reduceMotion) el.classList.add("pop");
      });
      $$('[data-gh="forks"]').forEach((el) => { el.textContent = fmt(stats.forks); });
      $$('[data-gh="stars-label"]').forEach((el) => { el.textContent = stats.stars === 1 ? "star" : "stars"; });
      $$('[data-gh="forks-label"]').forEach((el) => { el.textContent = stats.forks === 1 ? "fork" : "forks"; });
      $$("[data-gh-star]").forEach((a) => a.setAttribute("aria-label", `Star AutoAI on GitHub (${stats.stars} ${stats.stars === 1 ? "star" : "stars"})`));
      $$("[data-gh-proof]").forEach((el) => { el.hidden = false; requestAnimationFrame(() => el.classList.add("is-in")); });
    }
    let cached = null;
    try { cached = JSON.parse(localStorage.getItem(KEY) || "null"); } catch { /* storage blocked */ }
    if (cached && Number.isFinite(cached.stars)) render(cached, false);
    if (cached && Date.now() - cached.at < TTL) return;
    try {
      const res = await fetch(`https://api.github.com/repos/${REPO}`, { headers: { Accept: "application/vnd.github+json" } });
      if (!res.ok) return; // rate-limited or offline: keep the cached numbers, or show none
      const data = await res.json();
      const stats = { stars: Number(data.stargazers_count), forks: Number(data.forks_count), at: Date.now() };
      if (!Number.isFinite(stats.stars) || !Number.isFinite(stats.forks)) return;
      try { localStorage.setItem(KEY, JSON.stringify(stats)); } catch { /* storage blocked */ }
      render(stats, !cached);
    } catch { /* network error: leave as is */ }
  })();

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
  window.matchMedia("(min-width: 861px)").addEventListener("change", (e) => { if (e.matches) setMenu(false); });

  /* ------------------------------------------------------------ copy buttons */
  $$("[data-copy-text]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = btn.dataset.copyText;
      let ok = true;
      try { await navigator.clipboard.writeText(text); } catch { ok = false; }
      if (btn.classList.contains("cmd")) {
        if (ok) { btn.classList.add("done"); setTimeout(() => btn.classList.remove("done"), 1400); }
      } else {
        btn.textContent = ok ? "Copied" : "Select & copy";
        setTimeout(() => { btn.textContent = "Copy"; }, 1800);
      }
    });
  });

  /* ------------------------------------------------------------ 3D ASCII footer torus & wordmark tilt */
  const fFooter = $(".footer");
  const fCanvas = $(".footer-ascii3d");
  const fWord = $(".footer-wordmark");
  if (fFooter && fCanvas) {
    const ctx = fCanvas.getContext("2d");
    const GLYPHS = ".:;~=+*#%8@$";
    const PARTICLES = Array.from({ length: 180 }, (_, i) => {
      const a = (i * 2.399963) % (Math.PI * 2);
      const r = 1.6 + ((i * 37) % 100) / 48;
      return {
        a,
        r,
        y: (((i * 73) % 100) / 50 - 1) * 1.45,
        speed: 0.14 + ((i * 19) % 10) * 0.018,
        hue: i % 3 === 0 ? "orange" : i % 2 === 0 ? "violet" : "blue",
        size: 10 + (i % 4),
      };
    });

    let cw = 1, ch = 1, dpr = 1;
    let inView = true;
    let rafId = 0;
    let mx = 0, my = 0;       // target normalized pointer [-1, 1]
    let px = 0, py = 0;       // smoothed pointer
    let startTime = performance.now();

    function resize() {
      const rect = fCanvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      cw = Math.max(1, Math.round(rect.width));
      ch = Math.max(1, Math.round(rect.height));
      fCanvas.width = Math.round(cw * dpr);
      fCanvas.height = Math.round(ch * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function drawFrame(now) {
      const t = (now - startTime) * 0.001;
      px += (mx - px) * 0.06;
      py += (my - py) * 0.06;

      if (fWord && !reduceMotion) {
        fWord.style.setProperty("--fx", `${(-py * 8.5).toFixed(2)}deg`);
        fWord.style.setProperty("--fy", `${(px * 9.5).toFixed(2)}deg`);
      }

      ctx.clearRect(0, 0, cw, ch);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";

      const cell = cw < 700 ? 14 : 16;
      const cols = Math.floor(cw / cell);
      const rows = Math.floor(ch / cell);

      // 3D Torus rotation angles (gentle continuous motion + mouse tilt)
      const ax = 0.58 + py * 0.44 + Math.sin(t * 0.35) * 0.14;
      const az = t * 0.34 + px * 0.68;
      const cax = Math.cos(ax), sax = Math.sin(ax);
      const caz = Math.cos(az), saz = Math.sin(az);

      // Subtle background ASCII grid texture (matches memorable.sh aesthetic)
      ctx.font = `600 ${cw < 700 ? 11 : 13}px "Geist Mono", ui-monospace, monospace`;
      const cx = cw * 0.5;
      const cy = ch * 0.54;
      const scaleX = Math.min(cw * 0.62, 760);
      const scaleY = Math.min(ch * 0.92, 390);

      // Layer 1: volumetric 3D ASCII torus surface sampled in screen space
      const zbuf = new Float32Array(cols * rows);
      const lumBuf = new Float32Array(cols * rows);
      const colBuf = new Uint8Array(cols * rows); // 0=violet, 1=blue, 2=orange

      const uStep = 0.095;
      const vStep = 0.18;
      const R = 2.15;
      const r = 0.92;
      for (let u = 0; u < Math.PI * 2; u += uStep) {
        const cu = Math.cos(u), su = Math.sin(u);
        for (let v = 0; v < Math.PI * 2; v += vStep) {
          const cv = Math.cos(v), sv = Math.sin(v);
          const ox = (R + r * cv) * cu;
          const oy = (R + r * cv) * su;
          const oz = r * sv;

          // Rotate Z then X
          const x1 = ox * caz - oy * saz;
          const y1 = ox * saz + oy * caz;
          const y2 = y1 * cax - oz * sax;
          const z2 = y1 * sax + oz * cax;

          const depth = z2 + 4.7;
          if (depth <= 0.6) continue;
          const inv = 1 / depth;
          const sx = Math.round(((cx + x1 * scaleX * 1.5 * inv) / cell));
          const sy = Math.round(((cy + y2 * scaleY * 1.95 * inv) / cell));
          if (sx < 0 || sx >= cols || sy < 0 || sy >= rows) continue;

          // Rotate surface normal for specular 3D lighting
          const nx = cv * cu, ny = cv * su, nz = sv;
          const nx1 = nx * caz - ny * saz;
          const ny1 = nx * saz + ny * caz;
          const ny2 = ny1 * cax - nz * sax;
          const nz2 = ny1 * sax + nz * cax;

          const lum = Math.max(0, nx1 * -0.3 + ny2 * -0.4 + nz2 * 0.86);
          const idx = sy * cols + sx;
          if (inv > zbuf[idx]) {
            zbuf[idx] = inv;
            lumBuf[idx] = 0.22 + lum * 0.78;
            const wave = Math.sin(u * 2 + v - t * 0.95);
            colBuf[idx] = wave > 0.48 ? 2 : wave < -0.25 ? 1 : 0;
          }
        }
      }

      for (let ry = 0; ry < rows; ry++) {
        for (let rx = 0; rx < cols; rx++) {
          const idx = ry * cols + rx;
          const lum = lumBuf[idx];
          const pxPos = rx * cell + cell * 0.5;
          const pyPos = ry * cell + cell * 0.5;

          if (lum > 0.01) {
            const gi = Math.min(GLYPHS.length - 1, Math.floor(lum * (GLYPHS.length - 1)));
            const alpha = Math.min(1, 0.22 + lum * 0.78);
            const cType = colBuf[idx];
            ctx.fillStyle =
              cType === 2
                ? `rgba(240, 131, 75, ${alpha.toFixed(3)})`
                : cType === 1
                ? `rgba(110, 168, 255, ${alpha.toFixed(3)})`
                : `rgba(165, 132, 255, ${alpha.toFixed(3)})`;
            ctx.fillText(GLYPHS[gi], pxPos, pyPos);
          } else {
            // Wide subtle ambient ASCII matrix field
            const dist = Math.hypot((pxPos - cx) / (cw * 0.56), (pyPos - cy) / (ch * 0.64));
            if (dist < 1.15 && (rx * 11 + ry * 7) % 2 === 0) {
              const pulse = 0.45 + 0.55 * Math.sin(t * 1.15 + rx * 0.28 + ry * 0.41);
              const fa = (1 - dist / 1.15) * 0.22 * pulse;
              if (fa > 0.02) {
                ctx.fillStyle =
                  (rx + ry) % 5 === 0
                    ? `rgba(240, 131, 75, ${(fa * 0.85).toFixed(3)})`
                    : (rx + ry) % 3 === 0
                    ? `rgba(110, 168, 255, ${fa.toFixed(3)})`
                    : `rgba(139, 108, 255, ${fa.toFixed(3)})`;
                ctx.fillText(GLYPHS[(rx * 3 + ry + Math.floor(t * 2.2)) % GLYPHS.length], pxPos, pyPos);
              }
            }
          }
        }
      }

      // Layer 2: Orbiting 3D glowing glyph nodes
      for (const p of PARTICLES) {
        const ang = p.a + t * p.speed + px * 0.55;
        const ox = Math.cos(ang) * p.r;
        const oz = Math.sin(ang) * p.r;
        const oy = p.y * 0.72 + Math.sin(t * 0.7 + p.a * 2) * 0.12;
        const depth = oz + 4.4;
        if (depth < 0.8) continue;
        const inv = 1 / depth;
        const sx = cx + ox * scaleX * 1.25 * inv;
        const sy = cy + oy * scaleY * 1.15 * inv;
        if (sx < -20 || sx > cw + 20 || sy < -20 || sy > ch + 20) continue;
        const alpha = Math.min(0.65, Math.max(0.08, (inv - 0.14) * 2.2));
        ctx.fillStyle =
          p.hue === "orange"
            ? `rgba(240, 131, 75, ${alpha.toFixed(3)})`
            : p.hue === "blue"
            ? `rgba(95, 212, 194, ${alpha.toFixed(3)})`
            : `rgba(196, 178, 255, ${alpha.toFixed(3)})`;
        ctx.fillRect(sx, sy, Math.max(1.5, inv * 7), Math.max(1.5, inv * 7));
      }

      if (!reduceMotion && inView) {
        rafId = requestAnimationFrame(drawFrame);
      }
    }

    function startLoop() {
      if (rafId || reduceMotion) return;
      rafId = requestAnimationFrame(drawFrame);
    }
    function stopLoop() {
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    }

    fFooter.addEventListener("pointermove", (e) => {
      const r = fFooter.getBoundingClientRect();
      mx = ((e.clientX - r.left) / Math.max(1, r.width)) * 2 - 1;
      my = ((e.clientY - r.top) / Math.max(1, r.height)) * 2 - 1;
    });
    fFooter.addEventListener("pointerleave", () => { mx = 0; my = 0; });

    window.addEventListener("resize", () => {
      resize();
      if (reduceMotion) drawFrame(performance.now());
    });
    new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      if (inView) startLoop();
      else stopLoop();
    }, { threshold: 0.05 }).observe(fFooter);

    resize();
    if (reduceMotion) drawFrame(performance.now());
    else startLoop();
  }

  /* ------------------------------------------------------------ Promo video play overlay */
  const promoVideo = $("#promo-video");
  const promoOverlay = $(".video-play");
  if (promoVideo && promoOverlay) {
    const syncOverlay = () => promoOverlay.classList.toggle("is-hidden", !promoVideo.paused && !promoVideo.ended);
    promoVideo.addEventListener("play", syncOverlay);
    promoVideo.addEventListener("pause", syncOverlay);
    promoVideo.addEventListener("ended", syncOverlay);
    $$("[data-play-promo]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.preventDefault();
        promoVideo.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
        promoVideo.muted = false;
        const p = promoVideo.play();
        if (p && typeof p.catch === "function") p.catch(() => {});
      });
    });
  }
})();
