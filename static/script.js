// -------- SEND MESSAGE --------

async function sendMessage() {

    const input = document.getElementById("userInput");
    const query = input.value.trim();
    const chatPanel = document.getElementById("chatPanel");

    if (!query) return;

    // Show user message
    chatPanel.innerHTML += `<div class="user-msg">${query}</div>`;

    // Show loading message
    const loadingId = "loading-" + Date.now();
    chatPanel.innerHTML += `<div class="ai-msg" id="${loadingId}">⏳ Processing...</div>`;
    chatPanel.scrollTop = chatPanel.scrollHeight;

    try {
        const response = await fetch("/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query: query })
        });

        const data = await response.json();

        const loadingDiv = document.getElementById(loadingId);

        if (data.error) {
            loadingDiv.innerHTML = `<span style="color:red;">${data.error}</span>`;
            return;
        }

        // ===== Format Table =====
        let tableHTML = "";

        if (data.result.matching_rows_sample.length > 0) {

            tableHTML = "<table class='result-table'><tr>";

            Object.keys(data.result.matching_rows_sample[0]).forEach(key => {
                tableHTML += `<th>${key}</th>`;
            });

            tableHTML += "</tr>";

            data.result.matching_rows_sample.forEach(row => {
                tableHTML += "<tr>";
                Object.values(row).forEach(value => {
                    tableHTML += `<td>${value || "N/A"}</td>`;
                });
                tableHTML += "</tr>";
            });

            tableHTML += "</table>";
        } else {
            tableHTML = "No matching rows.";
        }

        // ===== AI Chat Response =====
        loadingDiv.innerHTML = `
            <div class="chat-card">
                <h4>📌 Structured Query</h4>
                <pre>${JSON.stringify(data.structured_query, null, 2)}</pre>

                <h4>🧾 Suggested SQL</h4>
                <pre>${data.suggested_sql}</pre>

                <h4>📊 Result Summary</h4>
                <p><b>Table:</b> ${data.result.table_name}</p>
                <p><b>Total Rows:</b> ${data.result.total_rows}</p>
                <p><b>Match Count:</b> ${data.result.match_count}</p>

                <h4>📂 Matching Rows</h4>
                ${tableHTML}

                <h4>🧠 Explanation</h4>
                <pre>${data.explanation}</pre>
            </div>
        `;

        chatPanel.scrollTop = chatPanel.scrollHeight;

    } catch (err) {
        document.getElementById(loadingId).innerHTML =
          `<span style="color:red;">Server error. Check backend.</span>`;
    }

    input.value = "";
}


// -------- ENTER KEY SUPPORT --------

document.getElementById("userInput").addEventListener("keydown", function(e) {
  if (e.key === "Enter") {
    e.preventDefault();
    sendMessage();
  }
});


// -------- SAVE REPORT FUNCTION --------

async function saveReport() {

  const resultBox = document.getElementById("resultContent");

  if (!resultBox.innerText.trim()) {
    alert("No AI result to save yet!");
    return;
  }

  const content = resultBox.innerText;

  try {

    const res = await fetch("/save-report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content })
    });

    const data = await res.json();

    alert("✅ Report saved in reports folder:\n" + data.file);

  } catch (err) {
    alert("❌ Failed to save report.");
  }
}


// -------- USER MENU --------

function toggleMenu() {
  const menu = document.getElementById("menuPopup");
  menu.style.display = menu.style.display === "block" ? "none" : "block";
}

function openProfile() {
  alert("Profile page coming soon 😄");
}

function logout() {
  window.location.href = "/";
}


// -------- AVATAR LETTER --------

const userName = "Admin";  // Later fetch from backend session
document.getElementById("avatarLetter").innerText =
  userName.charAt(0).toUpperCase();