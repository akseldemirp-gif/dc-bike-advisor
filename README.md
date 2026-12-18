# DC Bike Advisor

I built this for a question I have in DC. If I leave now, can I get a bike, take a route with decent bike lanes and find somewhere to return it?

Try Dupont Circle to Union Station. In my original investigation, riding an extra minute and a half increased the share of the trip on lanes or paths from 55% to 88%. The forecast gave a 68% chance of rain, so I would have taken Metro that day.

## Run it locally

Install [Anaconda or Miniconda](https://www.anaconda.com/download) and Git. In a terminal, run the following commands.

~~~sh
git clone https://github.com/akseldemirp-gif/dc-bike-advisor.git
cd dc-bike-advisor
conda create -n dc-bike-advisor python=3.12 -y
conda activate dc-bike-advisor
python -m pip install -r requirements.txt
python -m flask --app app run
~~~

Open [localhost:5000](http://127.0.0.1:5000) in your browser. Stop the server with Ctrl+C. To run it again, activate the environment and run the Flask command from the project folder.

No API keys, database or .env file are required. The optional BIKE_USER_AGENT environment variable sets the identifier sent to data providers. For example, run `export BIKE_USER_AGENT='DCBikeAdvisor/1.0 (your project contact)'` before starting Flask. Keep credentials out of the repository.

## Check a ride

1. The first page replays my investigation with saved rental locations, routes and simulated fair weather. The map background and optional overlays still need internet access.
2. Select **Check live trip** to look up current information. You can also enter two DC addresses or landmarks. Use the swap button to plan the return trip.
3. Check the recommendation and expand the weather details. Compare the solid green and dashed purple routes by selecting their cards. The cards compare displayed riding time and lane coverage. One route can win both. A single result gets no comparison labels. Lower-Traffic Route uses BRouter’s safety profile to favor quieter roads without measuring live traffic. Speed-Focused Route uses fastbike. Select a card or tap its map line to update the ride decision and Lime range check. Refresh keeps your selection when available. A new search favors an eligible ride, then the route that wins both comparisons, then the lower-traffic profile.
4. Turn on **Rentals** to find Bikeshare stations (red) and Lime vehicles (green). Tap or hover over a point for details. Open the nearby list for distances and counts. Refresh before leaving. A bike or dock can disappear between checks.

## How I make the recommendation

The app checks the coldest temperature, highest chance of rain and strongest wind for this hour and the next at the start. My cutoffs are below 3 °C, over 40% rain, over 32 km/h wind, US AQI above 100 or any active DC weather alert. A known problem takes priority over missing data. Without enough information, the app tells you what it could not check.

- **Capital Bikeshare** needs a rentable bike within 500 m of the start and an open return dock within 500 m of the destination.
- **Lime** needs one of the 15 closest available vehicles within 400 m with at least 1.3 times the ride distance in remaining range.
- Distances to rentals are straight-line estimates. Route times are cycling estimates between the entered places. They exclude walking and unlocking. Lane coverage includes marked lanes and bike paths, including painted lanes. It excludes shared-lane markings.

The app helps plan a trip. Use the rental provider to confirm parking, prices and availability and to unlock a vehicle.

## Tests

Run from the repository root with the Conda environment active.

~~~sh
python -m pytest -q
~~~

GitHub Actions runs the same tests on pushes and pull requests. The tests use saved or simulated inputs and cover the decision limits, invalid searches, missing providers, lane coverage and Flask responses. They work without contacting live services.

## Code and data

- `app.py` handles the form and collects results concurrently, allowing about 11 seconds for the trip lookup. `advisor.py` evaluates weather and rental options. `feeds.py` handles external data. The browser uses Leaflet directly for route selection and overlays.
- [Nominatim](https://nominatim.openstreetmap.org/) resolves addresses. The two example landmarks use saved coordinates. [BRouter](https://brouter.de/) supplies cycling profiles and segment tags from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
- [Capital Bikeshare](https://gbfs.lyft.com/gbfs/2.3/dca-cabi/en/station_status.json) and [Lime](https://data.lime.bike/api/partners/v2/gbfs/washington_dc/free_bike_status) provide availability. [Open-Meteo](https://open-meteo.com/) supplies weather and [air quality](https://open-meteo.com/en/docs/air-quality-api) using CAMS data. [NWS](https://www.weather.gov/documentation/services-web-api) supplies DC alerts.
- [Leaflet](https://leafletjs.com/) displays Esri Light Gray tiles and [DC GIS](https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Transportation_Bikes_Trails_WebMercator/MapServer) lanes and trails. DC overlays are separate from the route coverage estimate.

## Privacy and hosting

The form uses POST. The app keeps no trip database or address logs. Submitted places go to the geocoder when needed. External services receive coordinates or map areas to calculate the trip. Use public landmarks if you prefer.

For a small hosted demo on Linux, install the same requirements and run `gunicorn --workers 1 --threads 4 app:app` behind HTTPS. Keep one worker for the in-process geocoding rate limit. The built-in Flask server is for local use. Review each provider’s terms and limits before wider deployment, especially the [public Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/).

## Traffic lights

The route cards compare estimated traffic light counts. Turn on **Traffic lights** to see yellow markers for the selected route. Select a marker for its intersection name, or expand the list below the map for all crossings in ride order.

The app checks the [DDOT Traffic Signals inventory](https://maps2.dcgis.dc.gov/arcgis/rest/services/DCGIS_DATA/Transportation_Signs_Signals_Lights_WebMercator/MapServer/170) for active controllers within 20 meters of each route segment. It counts each controller once per route. A controller may cover several crossings, and a parallel street or overpass can produce a nearby match. Counts do not predict red lights or waiting times.

The citywide data is cached in memory for one hour. Missing or incomplete data disables the comparison. The sample uses a saved subset of the DDOT inventory for its two routes.
