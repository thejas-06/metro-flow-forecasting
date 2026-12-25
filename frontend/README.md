# Passenger dashboard

The FastAPI application serves this interface at its root. Check Demand accepts a station, local date and hour. Plan My Day displays a full-day forecast and compares up to three departure hours starting at the selected time. The station directory opens a forecast for the Bengaluru date.

The chart uses local DOM elements with keyboard focus and accessible hourly labels. The detailed table provides all hourly counts. Estimates describe historical boarding demand and have no live occupancy or service-status input.

Run `node --test tests/frontend.test.mjs` from the project root.
