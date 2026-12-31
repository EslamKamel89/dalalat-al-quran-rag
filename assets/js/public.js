// Hand off one question within this tab. The URL never contains the question.
function beginSearch(form) {
  const question = form.querySelector("input").value;
  try {
    sessionStorage.setItem("pendingQuestion", question);
  } catch {
    // Storage disabled: open the empty form without putting text in a URL.
  }
  location.assign(form.action);
}

function articleSearch() {
  return {
    state: "initial",
    async init() {
      // Wait for Alpine refs and HTMX listeners before submitting the landing question.
      await this.$nextTick();
      let pending;
      try {
        pending = sessionStorage.getItem("pendingQuestion");
        sessionStorage.removeItem("pendingQuestion");
      } catch {
        // Storage may be disabled. Returning from a citation still uses history.
      }
      if (pending) {
        this.$refs.input.value = pending;
        this.$refs.form.requestSubmit();
        return;
      }

      const saved = history.state?.articleSearch;
      if (!saved) return;
      this.$refs.input.value = saved.draft;
      this.$refs.results.innerHTML = saved.cards;
      this.state = "results";
      // Arabic fonts can change line wrapping and the position of the selected card.
      await document.fonts.ready;
      requestAnimationFrame(() => scrollTo(0, saved.y));
    },
    begin(event) {
      // hx-sync="this:drop" discards duplicate requests before this event.
      this.$refs.results.replaceChildren();
      history.replaceState(null, "");
      if (!this.$refs.input.value.trim()) {
        event.preventDefault();
        this.state = "invalid";
        return;
      }
      this.state = "loading";
    },
    finish(status) {
      if (status !== 200) {
        this.state = status === 422 ? "invalid" : "error";
        return;
      }
      this.state = "results";
      this.remember();
    },
    remember() {
      if (this.state !== "results") return;
      // A reader can edit the draft before opening a passage. Keep both versions.
      const articleSearch = {
        draft: this.$refs.input.value, cards: this.$refs.results.innerHTML, y: scrollY,
      };
      history.replaceState({articleSearch}, "");
    },
  };
}

function passageReader() {
  return {
    size: 2, highlight: false, notice: "",
    shareLink() {
      // Keep #chunk-2 when sharing a passage from the preview.
      return this.share({url: location.href}, "تم نسخ الرابط");
    },
    shareText() {
      // innerText skips the hidden preview article and preserves visible line breaks.
      return this.share({text: this.$refs.body.innerText}, `المشاركة غير متاحة. تم نسخ نص ${this.$root.dataset.subject}.`);
    },
    async share(data, fallback) {
      if (!navigator.share || (navigator.canShare && !navigator.canShare(data))) {
        return this.copyText(data.url ?? data.text, fallback);
      }
      this.$refs.copyMenu.open = false;
      this.$refs.copyButton.focus();
      try {
        await navigator.share(data);
      } catch (error) {
        if (error.name !== "AbortError") this.notice = "تعذّرت المشاركة. جرّب النسخ بدلًا منها.";
      }
    },
    async copyText(text, message = `تم نسخ نص ${this.$root.dataset.subject}`) {
      this.$refs.copyMenu.open = false;
      this.$refs.copyButton.focus();
      try {
        await navigator.clipboard.writeText(text);
        this.notice = message;
      } catch {
        this.notice = "تعذّر النسخ. تحقّق من إذن الحافظة.";
      }
    },
  };
}

function readerPreview() {
  return {
    ...passageReader(), chunk: 0, highlight: true,
    init() { this.select(); },
    select() {
      this.chunk = Number(/^#chunk-([123])$/.exec(location.hash)?.[1] || 0);
      this.notice = "";
      this.$nextTick(() => {
        document.getElementById("chunk-" + this.chunk)?.scrollIntoView({block: "center"});
      });
    },
  };
}
