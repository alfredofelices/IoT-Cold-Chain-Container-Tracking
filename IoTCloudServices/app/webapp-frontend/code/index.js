let map;

var server_address = "http://" + window.location.hostname + ":5003/";

window.initMap = initMap;
setInterval(initMap, 60000);

async function initMap(callback) {
    const position = { lat: 40.33256, lng: -3.76516 };
    const { Map } = await google.maps.importLibrary("maps");
    const { AdvancedMarkerElement, PinElement } = await google.maps.importLibrary("marker");

    const map = new Map(document.getElementById("map"), {
        center: position,
        zoom: 12,
        mapId: "DEMO_MAP_ID",
    });

    const infoWindow = new google.maps.InfoWindow();

    const address = server_address + "containers/active/";

    $.getJSON(address, function(result) {
        $.each(result, function(index, item) {
            const m_position = {
                lat: parseFloat(item.Latitude || item.latitude),
                lng: parseFloat(item.Longitude || item.longitude)
            };

            const pinTextGlyph = new google.maps.marker.PinElement({
                glyphText: "T",
                glyphColor: "white",
            });

            const marker = new google.maps.marker.AdvancedMarkerElement({
                map: map,
                position: m_position,
                content: pinTextGlyph,
                title: item.Container_id || item.container_id,
            });

            const containerId = item.Container_id || item.container_id;

            marker.addListener("click", () => {
                const contentString = `
                <div id="content">
                    <h3 class="firstHeading">${containerId}</h3>
                    <div id="bodyContent">
                        <p><a href="./telemetry.html?container=${containerId}">Telemetría</a></p>
                        <p><a href="./configuration.html?container=${containerId}">Configuración</a></p>
                    </div>
                </div>`;

                infoWindow.close();
                infoWindow.setContent(contentString);
                infoWindow.open(marker.map, marker);
            });
        });
    }).fail(function(xhr) {
        console.error("Error loading containers:", xhr.responseText);
    });
}
