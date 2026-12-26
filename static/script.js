// =========================================================
//  PostCraft — небольшие улучшения страницы:
//  1. счётчик символов в описании;
//  2. копирование готового поста;
//  3. публикация поста в VK;
//  4. отложенная публикация на выбранную дату.
// =========================================================

(function () {
  "use strict";

  // ---------- Счётчик символов ----------

  const description = document.getElementById("description");
  const counter = document.getElementById("descriptionCounter");

  function updateCounter() {
    if (!description || !counter) return;
    counter.textContent = description.value.length + " / " + description.maxLength;
  }

  if (description) {
    description.addEventListener("input", updateCounter);
    updateCounter();
  }

  // ---------- Сообщение (тост) ----------

  const toast = document.getElementById("toast");
  const toastText = document.getElementById("toastText");
  let toastTimer = null;

  function showToast(message, duration = 2300) {
    if (!toast || !toastText) return;

    toastText.textContent = message;
    toast.classList.add("is-visible");

    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toast.classList.remove("is-visible");
    }, duration);
  }

  // ---------- Копирование ----------

  // Запасной способ для браузеров, где нет Clipboard API.
  function fallbackCopy(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-9999px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();

    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (error) {
      copied = false;
    }

    document.body.removeChild(area);
    return copied;
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
    return fallbackCopy(text);
  }

  const copyButton = document.getElementById("copyButton");

  if (copyButton) {
    copyButton.addEventListener("click", async function () {
      const targetId = copyButton.getAttribute("data-target");
      const target = document.getElementById(targetId);

      if (!target) return;

      const text = target.textContent.trim();

      try {
        const copied = await copyText(text);
        if (copied) {
          showToast("Пост скопирован");
        } else {
          showToast("Не удалось скопировать");
        }
      } catch (error) {
        const copied = fallbackCopy(text);
        showToast(copied ? "Пост скопирован" : "Не удалось скопировать");
      }
    });
  }

  // ---------- Публикация в VK ----------

  // Токен VK хранится только на сервере (в .env).
  // Браузер отправляет текст на /publish или /schedule, а Flask обращается к VK API.
  const publishButton = document.getElementById("publishButton");
  const publishButtonText = document.getElementById("publishButtonText");
  const scheduleButton = document.getElementById("scheduleButton");
  const scheduleButtonText = document.getElementById("scheduleButtonText");
  const publishDateInput = document.getElementById("publishDate");
  const publishNote = document.getElementById("publishNote");
  const scheduleStatus = document.getElementById("scheduleStatus");

  // Постоянное сообщение о результате отложенной публикации.
  // Тост исчезает через несколько секунд, а этот текст остаётся на экране.
  function showScheduleStatus(message, isError) {
    if (!scheduleStatus) return;
    scheduleStatus.textContent = message;
    scheduleStatus.classList.toggle("is-error", Boolean(isError));
    scheduleStatus.hidden = false;
  }

  function clearScheduleStatus() {
    if (!scheduleStatus) return;
    scheduleStatus.hidden = true;
    scheduleStatus.textContent = "";
    scheduleStatus.classList.remove("is-error");
  }

  function pad2(value) {
    return String(value).padStart(2, "0");
  }

  // Значение для <input type="datetime-local"> в локальном времени.
  function toDateTimeLocalValue(date) {
    return (
      date.getFullYear() +
      "-" + pad2(date.getMonth() + 1) +
      "-" + pad2(date.getDate()) +
      "T" + pad2(date.getHours()) +
      ":" + pad2(date.getMinutes())
    );
  }

  function formatDateTime(date) {
    return date.toLocaleString("ru-RU", {
      day: "numeric",
      month: "long",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function errorMessage(error) {
    return error && error.message && error.message !== "Failed to fetch"
      ? error.message
      : "Нет связи с сервером. Попробуйте ещё раз.";
  }

  // Минимальная дата — на минуту вперёд, чтобы не выбрать прошедшее время.
  if (publishDateInput) {
    publishDateInput.min = toDateTimeLocalValue(new Date(Date.now() + 60000));
    publishDateInput.addEventListener("input", function () {
      // После успешного планирования не прячем сообщение об успехе.
      if (scheduleButton && scheduleButton.classList.contains("is-scheduled")) return;
      clearScheduleStatus();
    });
  }

  if (publishButton) {
    publishButton.addEventListener("click", async function () {
      if (publishButton.disabled) return;

      const target = document.getElementById("postText");
      if (!target) {
        showToast("Сначала сформируйте пост", 3500);
        return;
      }

      const defaultButtonText = "Опубликовать пост";
      publishButton.disabled = true;
      if (publishButtonText) {
        publishButtonText.textContent = "Публикуем…";
      }

      try {
        const response = await fetch("/publish", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: target.textContent.trim() }),
        });

        const result = await response.json().catch(function () {
          return {};
        });

        if (!response.ok || !result.ok) {
          throw new Error(result.error || "Не удалось опубликовать пост.");
        }

        publishButton.classList.add("is-published");
        if (publishButtonText) {
          publishButtonText.textContent = "Опубликовано";
        }
        if (scheduleButton) {
          scheduleButton.disabled = true;
        }
        clearScheduleStatus();

        if (publishNote) {
          publishNote.textContent = "Пост опубликован в VK. ";
          if (result.post_url) {
            const link = document.createElement("a");
            link.href = result.post_url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = "Открыть пост";
            publishNote.appendChild(link);
          }
        }

        showToast("Пост опубликован", 3500);
      } catch (error) {
        publishButton.disabled = false;
        if (publishButtonText) {
          publishButtonText.textContent = defaultButtonText;
        }
        showToast(errorMessage(error), 5000);
      }
    });
  }

  // ---------- Отложенная публикация ----------

  if (scheduleButton) {
    scheduleButton.addEventListener("click", async function () {
      if (scheduleButton.disabled) return;

      const target = document.getElementById("postText");
      if (!target) {
        showToast("Сначала сформируйте пост", 3500);
        return;
      }

      if (!publishDateInput || !publishDateInput.value) {
        showScheduleStatus("Выберите дату и время публикации.", true);
        showToast("Выберите дату и время публикации", 3500);
        if (publishDateInput) publishDateInput.focus();
        return;
      }

      const publishDate = new Date(publishDateInput.value);
      if (Number.isNaN(publishDate.getTime())) {
        showScheduleStatus("Выберите корректную дату и время.", true);
        showToast("Выберите корректную дату и время", 3500);
        return;
      }

      if (publishDate.getTime() <= Date.now() + 60000) {
        showScheduleStatus("Дата публикации должна быть минимум на минуту в будущем.", true);
        showToast("Дата публикации должна быть минимум на минуту в будущем", 4000);
        return;
      }

      clearScheduleStatus();
      const defaultButtonText = "Отложить публикацию";
      scheduleButton.disabled = true;
      if (scheduleButtonText) {
        scheduleButtonText.textContent = "Откладываем…";
      }

      try {
        const response = await fetch("/schedule", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: target.textContent.trim(),
            // VK принимает Unix-время в секундах.
            publish_date: Math.floor(publishDate.getTime() / 1000),
          }),
        });

        const result = await response.json().catch(function () {
          return {};
        });

        if (!response.ok || !result.ok) {
          throw new Error(result.error || "Не удалось отложить публикацию.");
        }

        scheduleButton.classList.add("is-scheduled");
        if (scheduleButtonText) {
          scheduleButtonText.textContent = "Отложено";
        }
        // Запись уже запланирована — не даём случайно создать дубль.
        if (publishButton) {
          publishButton.disabled = true;
        }

        const postNumber = result.post_id ? " №" + result.post_id : "";
        showScheduleStatus(
          "VK принял отложенную запись" +
            postNumber +
            ". Она выйдет " +
            formatDateTime(publishDate) +
            ". Проверить запись можно в разделе «Отложенные записи» сообщества.",
          false
        );

        if (publishNote) {
          publishNote.textContent =
            "Публикация запланирована на " +
            formatDateTime(publishDate) +
            ". Пост появится в сообществе в это время.";
        }

        showToast("Публикация отложена", 4000);
      } catch (error) {
        const message = errorMessage(error);
        scheduleButton.disabled = false;
        if (scheduleButtonText) {
          scheduleButtonText.textContent = defaultButtonText;
        }
        showScheduleStatus(message, true);
        showToast(message, 5000);
      }
    });
  }
})();
