var server_address = "http://" + window.location.hostname + ":5003/";

window.onload = search_container_configuration;

function search_container_configuration() {
    const urlParams = new URLSearchParams(window.location.search);
    const mycontainer = urlParams.get('container');

    if (!mycontainer) {
        console.error("No container specified in URL");
        return;
    }

    const body = {
        container_id: mycontainer
    };

    const address = server_address + "containers/config/";

    let container = document.getElementById("configuration_viewer");

    let table = document.createElement("table");

    $.getJSON(address, body, function(result) {
        console.log("Datos recibidos:", result);

        let thead = document.createElement("thead");
        let headerRow = document.createElement("tr");

        let th1 = document.createElement("th");
        th1.innerText = "Frecuencia de Sensor";
        let th2 = document.createElement("th");
        th2.innerText = "Frecuencia de Telemetría";

        headerRow.appendChild(th1);
        headerRow.appendChild(th2);
        thead.appendChild(headerRow);
        table.appendChild(thead);

        let tbody = document.createElement("tbody");
        const dataList = Array.isArray(result) ? result : [result];

        $.each(dataList, function(index, item) {
            let tr = document.createElement("tr");

            let td1 = document.createElement("td");
            td1.innerText = item.sensors_rate || "N/A";

            let td2 = document.createElement("td");
            td2.innerText = item.telemetry_rate || "N/A";

            tr.appendChild(td1);
            tr.appendChild(td2);
            tbody.appendChild(tr);
        });

        table.appendChild(tbody);
    }).fail(function(xhr) {
        console.error("Error fetching config:", xhr.responseText);
    });

    container.appendChild(table);
}
window.update_configuration = update_configuration;
function update_configuration() {
    const urlParams = new URLSearchParams(window.location.search);
    const mycontainer = urlParams.get('container');

    const inputSampling = document.getElementById("samplingFrequencyInputText");
    const inputRate = document.getElementById("sendingFrequencyInputText");

    const samplingFrequency = inputSampling && inputSampling.value
        ? parseFloat(inputSampling.value).toFixed(1)
        : "2.0";
    const sendingFrequency = inputRate && inputRate.value
        ? parseFloat(inputRate.value).toFixed(1)
        : "2.0";

    const body = {
        container_id: mycontainer,
        sampling: samplingFrequency,
        rate: sendingFrequency
    };

    console.log("Cuerpo del POST:", body);

    $.post(server_address + "containers/config/", body, function(data, status) {
        alert("Configuración actualizada correctamente");
    }).fail(function(xhr) {
        console.error("Error en el envío:", xhr.responseText);
        alert("Error al actualizar la configuración");
    });
}
