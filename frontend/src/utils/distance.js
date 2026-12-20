/**
 * 距离显示工具
 */

// 小于此距离视为「附近」（后端距离四舍五入到 0.1km，同址会得到 0）
const NEARBY_THRESHOLD_KM = 0.1

/**
 * 是否近到该用模糊描述取代精确距离
 *
 * 同一座标会算出 0 公里，直接显示「0m」既奇怪又等于昭告双方在同一个点上，
 * 因此极近距离一律模糊化。
 *
 * @param {number|null|undefined} km
 * @returns {boolean}
 */
export function isNearby(km) {
  return km !== null && km !== undefined && km < NEARBY_THRESHOLD_KM
}

/**
 * 格式化距离显示
 *
 * 后端在无位置资料时回传 null（不是 0），呼叫端请用 `!= null` 判断是否有距离，
 * 别用 falsy 判断——0 公里是合法距离。
 *
 * @param {number|null|undefined} km
 * @returns {string} 例：'附近'、'800m'、'2.4km'、'133km'；无距离时为空字串
 */
export function formatDistance(km) {
  if (km === null || km === undefined) return ''
  if (isNearby(km)) return '附近'
  if (km < 1) return `${Math.round(km * 1000)}m`
  if (km < 10) return `${km.toFixed(1)}km`
  return `${Math.round(km)}km`
}
