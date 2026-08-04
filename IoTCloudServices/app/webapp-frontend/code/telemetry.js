var server_address = "http://" + window.location.hostname + ":5003/";

window.onload = search_container_telemetry;

function search_container_telemetry() {
    const urlParams = new URLSearchParams(window.location.search);
    const mycontainer = urlParams.get('container');

    if (!mycontainer) {
        console.error("No container specified in URL");
        return;
    }

    const address = server_address + "containers/telemetry/";

    const body = {
        container_id: mycontainer
    };

    let container = document.getElementById("telemetry_list");

    let table = document.createElement("table");

    let thead = document.createElement("thead");
    let headerRow = document.createElement("tr");

    const columns = [
        "Timestamp", "Temperatura", "Humedad",
        "Latitud", "Longitud", "Puerta Abierta",
        "Conductor", "Ventilador"
    ];

    columns.forEach(function(col) {
        let th = document.createElement("th");
        th.innerText = col;
        headerRow.appendChild(th);
    });

    thead.appendChild(headerRow);
    table.appendChild(thead);

    $.getJSON(address, body, function(result) {
        console.log("Telemetrías recibidas:", result);

        let tbody = document.createElement("tbody");
        const dataList = Array.isArray(result) ? result : [result];

        $.each(dataList, function(index, item) {
            let tr = document.createElement("tr");

            const timestamp = item.time_stamp
                ? new Date(item.time_stamp * 1000).toLocaleString()
                : (item.Timestamp || "N/A");

            const fields = [
                timestamp,
                item.temperature !== undefined ? item.temperature : (item.Temperature || "N/A"),
                item.humidity !== undefined ? item.humidity : (item.Humidity || "N/A"),
                item.latitude !== undefined ? item.latitude : (item.Latitude || "N/A"),
                item.longitude !== undefined ? item.longitude : (item.Longitude || "N/A"),
                item.door_open !== undefined ? (item.door_open ? "Sí" : "No") : "N/A",
                item.current_driver_id || item.Driver || "N/A",
                item.refrigerator_fan !== undefined ? item.refrigerator_fan : (item.Refrigerator_Fan || "N/A")
            ];

            fields.forEach(function(value) {
                let td = document.createElement("td");
                td.innerText = value;
                tr.appendChild(td);
            });

            tbody.appendChild(tr);
        });

        table.appendChild(tbody);
    }).fail(function(xhr) {
        console.error("Error fetching telemetry:", xhr.responseText);
        let tbody = document.createElement("tbody");
        let tr = document.createElement("tr");
        let td = document.createElement("td");
        td.colSpan = columns.length;
        td.innerText = "No se encontraron telemetrías en el último minuto.";
        tr.appendChild(td);
        tbody.appendChild(tr);
        table.appendChild(tbody);
    });

    container.appendChild(table);
}
