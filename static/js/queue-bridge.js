// Glue between the 3D station model (/3d) and GEF_system. Same origin as the API.
// A queue belongs to ONE station and ONE category: fuel | metan | propan | elektr.
// Writing needs a logged-in admin (cookie). Sensors / cameras on a server call the API with the header
// x-gef-queue-key instead - never put that key into browser code.
import { api } from "./api.js";

export const readQueue = category => api("/queue" + (category ? `?category=${category}` : ""));

// reading = { cars, wait_min?, green_max?, yellow_max? }
export const pushQueue = (stationId, category, reading) =>
  api(`/stations/${stationId}/queue/${category}`, { method: "PUT", body: reading });

// items = [{ station_id, category, cars, wait_min?, green_max?, yellow_max? }]
export const pushQueueBulk = items => api("/queue/bulk", { method: "POST", body: { items } });
