document.addEventListener("DOMContentLoaded", function () {

  // === Month abbreviations ===
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function formatDateToDDMMMYYYY(date) {
    let day = String(date.getDate()).padStart(2, '0');
    let month = monthNames[date.getMonth()];
    let year = date.getFullYear();
    return `${day}-${month}-${year}`;
  }

  function parseDateString(str) {
    if (!str) return null;
    let parts;
    if (str.includes("-")) {
      parts = str.split("-");
    } else if (str.includes("/")) {
      parts = str.split("/");
    } else if (/^\d{6}$/.test(str)) {
      const dd = parseInt(str.substring(0, 2));
      const mm = parseInt(str.substring(2, 4)) - 1;
      const yy = parseInt(str.substring(4, 6)) + 2000;
      return new Date(yy, mm, dd);
    } else if (/^\d{8}$/.test(str)) {
      const dd = parseInt(str.substring(0, 2));
      const mm = parseInt(str.substring(2, 4)) - 1;
      const yyyy = parseInt(str.substring(4, 8));
      return new Date(yyyy, mm, dd);
    }
    if (!parts || parts.length !== 3) return null;

    if (parts[0].length === 4) {
      // YYYY-MM-DD
      return new Date(parts[0], parseInt(parts[1]) - 1, parts[2]);
    } else {
      // DD-MM-YYYY or DD/MM/YYYY
      return new Date(parts[2], parseInt(parts[1]) - 1, parts[0]);
    }
  }

  // === Inputs and elements ===
  const dateRangeSelect = document.getElementById("dateRange");
  const dateFromInput = document.getElementById("dateFrom");
  const dateToInput = document.getElementById("dateTo");
  const selectedDateFrom = document.getElementById("selectedDateFrom");
  const selectedDateTo = document.getElementById("selectedDateTo");
  const dateRangeDisplay = document.getElementById("selectedDateRange")?.closest("p");
  const dateFromDisplay = selectedDateFrom?.closest("p");
  const dateToDisplay = selectedDateTo?.closest("p");

  // Always hide Date Range display, always show Date From / Date To
  if (dateRangeDisplay) dateRangeDisplay.style.display = "none";
  if (dateFromDisplay) dateFromDisplay.style.display = "";
  if (dateToDisplay) dateToDisplay.style.display = "";

  // Add a flag to track first load
let firstLoad = true;

function updateDatesBasedOnRange() {
  const range = dateRangeSelect?.value;
  if (!range) return;

  let fromDate, toDate;
  const today = new Date();

  function startOfWeek(date) {
    const d = new Date(date);
    const day = d.getDay();
    const diff = d.getDate() - day + (day === 0 ? -6 : 1);
    return new Date(d.setDate(diff));
  }
  function endOfWeek(date) {
    const start = startOfWeek(date);
    return new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6);
  }
  function ymd(date) {
    return date.toISOString().split("T")[0];
  }

  // === Special handling for N/A ===
  if (range === "selectDate" || range === "na") {
    // Use whatever the user typed
    if (dateFromInput && dateToInput) {
      if (selectedDateFrom) selectedDateFrom.textContent =
        dateFromInput.value ? formatDateToDDMMMYYYY(parseDateString(dateFromInput.value)) : "";
      if (selectedDateTo) selectedDateTo.textContent =
        dateToInput.value ? formatDateToDDMMMYYYY(parseDateString(dateToInput.value)) : "";
    }
    return; // Don’t auto-fill
  }

  // === Normal preset ranges ===
  switch (range) {
    case "allDates":
      fromDate = new Date(2000, 0, 1);
      toDate = today;
      break;
    case "today":
      fromDate = today;
      toDate = today;
      break;
    case "thisWeek":
      fromDate = startOfWeek(today);
      toDate = endOfWeek(today);
      break;
    case "weekToDate":
      fromDate = startOfWeek(today);
      toDate = today;
      break;
    case "thisMonth":
      fromDate = new Date(today.getFullYear(), today.getMonth(), 1);
      toDate = new Date(today.getFullYear(), today.getMonth() + 1, 0);
      break;
    case "monthToDate":
      fromDate = new Date(today.getFullYear(), today.getMonth(), 1);
      toDate = today;
      break;
    case "lastMonth":
      fromDate = new Date(today.getFullYear(), today.getMonth() - 1, 1);
      toDate = new Date(today.getFullYear(), today.getMonth(), 0);
      break;
    case "lastMonthToDate":
      fromDate = new Date(today.getFullYear(), today.getMonth() - 1, 1);
      toDate = today;
      break;
    case "thisYear":
      fromDate = new Date(today.getFullYear(), 0, 1);
      toDate = new Date(today.getFullYear(), 11, 31);
      break;
    case "yearToDate":
      fromDate = new Date(today.getFullYear(), 0, 1);
      toDate = today;
      break;
    default:
      fromDate = today;
      toDate = today;
  }

  if (dateFromInput) dateFromInput.value = ymd(fromDate);
  if (dateToInput) dateToInput.value = ymd(toDate);
  if (selectedDateFrom) selectedDateFrom.textContent = formatDateToDDMMMYYYY(fromDate);
  if (selectedDateTo) selectedDateTo.textContent = formatDateToDDMMMYYYY(toDate);
}


// First run
updateDatesBasedOnRange();
firstLoad = false;

// On dropdown change, always update
dateRangeSelect?.addEventListener("change", updateDatesBasedOnRange);


  // Run once on load
  updateDatesBasedOnRange();
  dateRangeSelect?.addEventListener("change", updateDatesBasedOnRange);

  // === Format date cells in table ===
document.querySelectorAll(".styled-table tbody tr td.date-cell").forEach(cell => {
  const txt = cell.textContent.trim();

  // If already formatted like 01-Jan-26, DO NOTHING
  if (/^\d{2}-[A-Za-z]{3}-\d{2,4}$/.test(txt)) return;

  let parsed = parseDateString(txt);
  if (parsed) cell.textContent = formatDateToDDMMMYYYY(parsed);
});



  // === Toggle date inputs availability ===
  function toggleDateInputs() {
    if (!dateRangeSelect || !dateFromInput || !dateToInput) return;
    if (dateRangeSelect.value === "na") {
      dateFromInput.disabled = false;
      dateToInput.disabled = false;
    } else {
      dateFromInput.disabled = true;
      dateToInput.disabled = true;
    }
  }
  toggleDateInputs();
  dateRangeSelect?.addEventListener("change", toggleDateInputs);

  // === Update report heading based on transaction type ===
  const transactionType = document.getElementById("transactionType");
  const reportHeading = document.getElementById("reportHeading");
  if (transactionType && reportHeading) {
    transactionType.addEventListener("change", function () {
      const selectedValue = transactionType.value;
      if (selectedValue === "SI") {
        reportHeading.textContent = "Sales Invoice Report";
      } else if (selectedValue === "SC") {
        reportHeading.textContent = "Sales Credit Report";
      } else {
        reportHeading.textContent = "Sale Invoices / Credits (By Date)";
      }
    });
  }

  // === Pagination Enter key ===
  const pageInput = document.getElementById("goto-page-input");
  if (pageInput) {
    pageInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        const maxPage = parseInt(this.max);
        const page = parseInt(this.value);
        if (page >= 1 && page <= maxPage) {
          const form = this.closest("form");
          const ensureHidden = (name, value) => {
            if (!form.querySelector(`input[name="${name}"]`)) {
              const hiddenInput = document.createElement("input");
              hiddenInput.type = "hidden";
              hiddenInput.name = name;
              hiddenInput.value = value || "";
              form.appendChild(hiddenInput);
            }
          };
          ensureHidden("dateFrom", dateFromInput?.value);
          ensureHidden("dateTo", dateToInput?.value);
          ensureHidden("dateRange", dateRangeSelect?.value);
          form.submit();
        } else {
          alert("Page number must be between 1 and " + maxPage);
        }
      }
    });
  }

});

// === Print report ===
// === Print report (Using a hidden iframe) ===
document.getElementById("printReport")?.addEventListener("click", function (e) {
  e.preventDefault(); // Stop standard button behavior
  
  // Get the current URL (which already contains all the GET form filters)
  let url = new URL(window.location.href);
  
  // Add the print flag
  url.searchParams.set('print', 'true');
  
  // Remove the old hidden iframe if the user is printing again
  let oldFrame = document.getElementById("hiddenPrintFrame");
  if (oldFrame) {
      oldFrame.remove();
  }

  // Create a new hidden iframe
  let iframe = document.createElement("iframe");
  iframe.id = "hiddenPrintFrame";
  
  // Hide it off-screen (using display:none breaks printing in Firefox)
  iframe.style.position = "absolute";
  iframe.style.top = "-9999px";
  iframe.style.width = "1px";
  iframe.style.height = "1px";
  
  // Load the full report into the iframe
  iframe.src = url.toString();
  
  // Attach the iframe to the document
  document.body.appendChild(iframe);
});

// === Download as Excel ===
document.getElementById("downloadExcel")?.addEventListener("click", function () {
  let table = document.querySelector(".styled-table");
  if (!table) return;
  let tableHtml = table.outerHTML.replace(/ /g, "%20");
  let filename = "report.xlsx";
  let downloadLink = document.createElement("a");
  downloadLink.href = "data:application/vnd.ms-excel," + tableHtml;
  downloadLink.download = filename;
  downloadLink.click();
});

// === Print styling adjustments ===
window.addEventListener("beforeprint", () => {
  const container = document.querySelector(".table-container");
  const table = container?.querySelector(".styled-table");
  if (table?.scrollWidth > container.clientWidth) {
    container.classList.add("wide-table");
  } else {
    container.classList.remove("wide-table");
  }
});
window.addEventListener("afterprint", () => {
  document.querySelector(".table-container")?.classList.remove("wide-table");
});


 // === Select2 initialization ===
  $(".select2").select2({
    placeholder: function () {
      return $(this).data("placeholder") || "Select an option";
    },
    allowClear: true,
    width: "100%",
  });


  // ===============================
// SALE DETAIL PAGE FIX ONLY
// ===============================
(function () {

  const dateRangeSelect = document.getElementById("dateRange");
  const dateFromInput = document.getElementById("dateFrom");
  const dateToInput = document.getElementById("dateTo");

  if (!dateRangeSelect || !dateFromInput || !dateToInput) return;

  function isManualMode(value) {
    return value === "na" || value === "selectDate";
  }

  function applyToggle() {
    const val = dateRangeSelect.value;

    const manual = isManualMode(val);

    dateFromInput.disabled = !manual;
    dateToInput.disabled = !manual;
  }

  // Run on load
  applyToggle();

  // Run on change
  dateRangeSelect.addEventListener("change", applyToggle);

})();