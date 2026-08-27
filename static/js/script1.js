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


  //to repeat questions 40 times


document.addEventListener("DOMContentLoaded", function () {
    let questionCount = 0;
    const maxQuestions = 40;

    const addQuestionBtn = document.getElementById("addQuestionBtn");
    const container = document.getElementById("questionsContainer");

    addQuestionBtn.addEventListener("click", function () {
        if (questionCount >= maxQuestions) {
            alert("You can only add up to 40 questions.");
            return;
        }

        questionCount++;

        const div = document.createElement("div");
        div.classList.add("skills-card", "mb-4", "bg-#e7effb");  // keep your card style
        div.innerHTML = `
          <div class="section-header p-2">
            <h6><b>Question ${questionCount}</b></h6>

            <input type="text" class="form-control mb-3" name="questions[]" placeholder="Enter question" required>

            <div class="d-flex gap-2 mb-2">
              <input type="text" class="form-control" name="option_a[]" placeholder="Option A" required>
              <input type="text" class="form-control" name="option_b[]" placeholder="Option B" required>
            </div>
            <div class="d-flex gap-2 mb-2">
              <input type="text" class="form-control" name="option_c[]" placeholder="Option C" required>
              <input type="text" class="form-control" name="option_d[]" placeholder="Option D" required>
            </div>

            <label class="form-label">Correct Answer</label>
            <select class="form-select text-muted" name="correct_Answer[]" required>
              <option disabled selected>Select Correct Answer</option>
              <option value="A">Option A</option>
              <option value="B">Option B</option>
              <option value="C">Option C</option>
              <option value="D">Option D</option>
            </select>
          </div>
        `;
        container.appendChild(div);
    });
});

