import type { WeatherSource } from '../../types/trip'

/**
 * Open-Meteo's data is licensed CC BY 4.0, which requires crediting it wherever it is shown. Used before
 * any analysis has loaded, so the credit is on screen from the start; the API's own `source` replaces it.
 */
export const OPEN_METEO_SOURCE: WeatherSource = {
  name: 'Open-Meteo',
  url: 'https://open-meteo.com/',
  license: 'CC BY 4.0',
}
