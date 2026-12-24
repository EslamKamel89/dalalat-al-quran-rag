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

function searchPreview() {
  return {
    question: "", submitted: "", state: "initial", timer: null,
    init() {
      let pending;
      try {
        pending = sessionStorage.getItem("pendingQuestion");
        sessionStorage.removeItem("pendingQuestion");
      } catch {}
      // Returning from #chunk-2 restores this history entry without resubmission.
      this.question = pending || history.state?.submitted || "";
      if (pending) this.submit();
      else if (this.question) {
        this.submitted = this.question;
        this.state = "results";
      }
    },
    submit() {
      clearTimeout(this.timer);
      if (!this.question.trim()) {
        this.state = "invalid";
        return;
      }
      this.submitted = this.question;
      history.replaceState({submitted: this.submitted}, "");
      this.state = "loading";
      this.timer = setTimeout(() => { this.state = "results"; }, 350);
    },
  };
}

function readerPreview() {
  return {
    chunk: 0, highlight: true, size: 1, notice: "",
    init() { this.select(); },
    select() {
      this.chunk = Number(/^#chunk-([123])$/.exec(location.hash)?.[1] || 0);
      this.notice = "";
      this.$nextTick(() => {
        document.getElementById("chunk-" + this.chunk)?.scrollIntoView({block: "center"});
      });
    },
    async copyLink() {
      try {
        await navigator.clipboard.writeText(location.href);
        this.notice = "تم نسخ الرابط";
      } catch {
        this.notice = "تعذّر النسخ. انسخ الرابط من شريط العنوان.";
      }
    },
  };
}
