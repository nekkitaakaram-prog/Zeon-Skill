// Email form submit → show OTP form
document.addEventListener("DOMContentLoaded", function () {
  let loginForm = document.getElementById("login-email");
  let otpForm = document.getElementById("login-otp");
  let emailInput = document.getElementById("email");

  if (loginForm) {   // ✅ check if element exists
    loginForm.addEventListener("submit", function (e) {
      e.preventDefault();
      const email = emailInput.value.trim();

      if (email === "") {
        alert("Please enter your email.");
        return;
      }

      if (email.includes("@") && email.includes(".")) {
        loginForm.classList.add("d-none");
        otpForm.classList.remove("d-none");
      } else {
        alert("Please enter a valid email.");
      }
    });
  } else {
    console.error("login-email form not found in DOM.");
  }
});



// ---------------------------------------------------------------
// Create-skill page: add questions (manually or from AI)
// ---------------------------------------------------------------
document.addEventListener("DOMContentLoaded", function () {
  const addQuestionBtn = document.getElementById("addQuestionBtn");
  const container = document.getElementById("questionsContainer");
  if (!addQuestionBtn || !container) return;   // not the create-skill page

  const maxQuestions = 40;
  let questionCount = 0;

  function esc(text) {
    const d = document.createElement("div");
    d.textContent = text || "";
    return d.innerHTML.replace(/"/g, "&quot;");
  }

  function addQuestion(data) {
    if (questionCount >= maxQuestions) {
      alert("You can only add up to 40 questions.");
      return;
    }
    questionCount++;
    data = data || { question: "", options: ["", "", "", ""], correct: "", explanation: "" };
    const letters = ["A", "B", "C", "D"];

    const div = document.createElement("div");
    div.classList.add("skills-card", "mb-4");
    div.innerHTML = `
      <div class="section-header p-2">
        <h6><b>Question ${questionCount}</b></h6>
        <input type="text" class="form-control mb-3" name="questions[]" placeholder="Enter question" value="${esc(data.question)}" required>
        <div class="d-flex gap-2 mb-2">
          <input type="text" class="form-control" name="option_a[]" placeholder="Option A" value="${esc(data.options[0])}" required>
          <input type="text" class="form-control" name="option_b[]" placeholder="Option B" value="${esc(data.options[1])}" required>
        </div>
        <div class="d-flex gap-2 mb-2">
          <input type="text" class="form-control" name="option_c[]" placeholder="Option C" value="${esc(data.options[2])}" required>
          <input type="text" class="form-control" name="option_d[]" placeholder="Option D" value="${esc(data.options[3])}" required>
        </div>
        <label class="form-label">Correct Answer</label>
        <select class="form-select text-muted mb-2" name="correct_answer[]" required>
          <option value="" disabled ${data.correct ? "" : "selected"}>Select Correct Answer</option>
          ${letters.map(l => `<option value="${l}" ${data.correct === l ? "selected" : ""}>Option ${l}</option>`).join("")}
        </select>
        <input type="text" class="form-control" name="explanations[]" placeholder="Explanation shown to students (optional)" value="${esc(data.explanation)}">
      </div>`;
    container.appendChild(div);
  }

  addQuestionBtn.addEventListener("click", () => addQuestion());

  // ---- AI generation ----
  const aiBtn = document.getElementById("aiGenerateBtn");
  if (aiBtn) {
    aiBtn.addEventListener("click", async function () {
      const topic = document.getElementById("aiTopic").value.trim();
      const count = document.getElementById("aiCount").value;
      const level = document.querySelector('select[name="level"]').value;
      const status = document.getElementById("aiStatus");
      const csrf = document.querySelector('input[name="csrf_token"]').value;
      if (!topic) { status.textContent = "Enter a topic first."; return; }

      aiBtn.disabled = true;
      status.textContent = "Generating...";
      try {
        const res = await fetch("/admin/ai/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({ topic, count, level: level.startsWith("Select") ? "Intermediate" : level })
        });
        const out = await res.json();
        if (!res.ok) { status.textContent = out.error || "Something went wrong."; return; }
        out.questions.forEach(addQuestion);
        status.textContent = `Added ${out.questions.length} questions. Please review them.`;
      } catch (e) {
        status.textContent = "Network error. Try again.";
      } finally {
        aiBtn.disabled = false;
      }
    });
  }
});
