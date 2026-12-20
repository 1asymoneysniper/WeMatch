/**
 * 前端环境设定唯一出口
 *
 * 预设采同源相对路径：dev 由 Vite proxy 转发（见 vite.config.js），
 * prod 由反向代理转发，无需设定任何环境变数。
 * 仅在前后端拆网域部署时，才透过 .env 的 VITE_* 变数覆写（见 .env.example）。
 *
 * 禁止在其他档案直接写死 localhost 或读取 import.meta.env。
 */

/** API 基础路径 */
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api'

/** 媒体档案基础网址；同源部署时为空字串，直接使用后端回传的相对路径 */
export const MEDIA_BASE_URL = import.meta.env.VITE_MEDIA_BASE_URL || ''

/**
 * 取得 WebSocket 连线网址
 * @returns {string} 完整的 ws(s):// 网址
 */
export function getWebSocketUrl() {
  if (import.meta.env.VITE_WS_URL) {
    return import.meta.env.VITE_WS_URL
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/ws`
}

/**
 * 将后端回传的媒体路径转为可显示的网址
 * @param {string} url - 后端回传的路径（相对路径或完整网址）
 * @returns {string} 可用于 <img src> 的网址
 */
export function getMediaUrl(url) {
  if (!url) return ''
  if (url.startsWith('http')) return url
  return `${MEDIA_BASE_URL}${url}`
}
