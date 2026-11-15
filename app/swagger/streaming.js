async function showTracking(response, panel) {
  try {
    const body = response.body.pipeThrough(new TextDecoderStream());
    for await (const chunk of body) {
      panel.textContent += chunk;
    }
  } catch {
    panel.textContent += "\nСоединение прервано.\n";
  }
}

SwaggerUIBundle({
  url: "openapi.json",
  dom_id: "#swagger-ui",
  deepLinking: true,
  showCommonExtensions: true,
  presets: [SwaggerUIBundle.presets.apis],
  requestInterceptor(request) {
    const url = new URL(request.url, window.location.href);
    if (url.origin !== window.location.origin || !/\/delivery\/\d+\/track$/.test(url.pathname)) {
      return request;
    }

    // Swagger читает весь ответ для своей таблицы. Копия позволяет показать его сразу.
    request.userFetch = async (resource, options) => {
      const operation = document.querySelector('.opblock[id$="-track_delivery"]');
      operation?.querySelector(".delivery-live-status")?.remove();
      const response = await fetch(resource, options);
      if (operation && response.ok && response.body) {
        const output = document.createElement("pre");
        output.className = "delivery-live-status";
        output.setAttribute("aria-live", "polite");
        output.style.margin = "0 20px 16px";
        output.textContent = "Статусы доставки в реальном времени\n";
        operation.querySelector(".opblock-summary").after(output);
        void showTracking(response.clone(), output);
      }
      return response;
    };
    return request;
  },
});
