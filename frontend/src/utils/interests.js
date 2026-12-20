/**
 * 兴趣显示工具
 */

/**
 * 依「共同兴趣优先」排序并标记兴趣标签
 *
 * 共同兴趣（配对理由）排到最前面并标记 common，其余依原顺序补后，总数封顶。
 * 后端只在探索候选人与配对列表回传 common_interests，其他来源缺栏位时
 * 退化成单纯的兴趣列表（全部 common: false），不会出错。
 *
 * @param {{ interests?: string[], common_interests?: string[] }} user
 * @param {number} limit - 最多回传几个
 * @returns {{ name: string, common: boolean }[]}
 */
export function displayInterests(user, limit) {
  const common = new Set(user?.common_interests || [])
  const interests = user?.interests || []
  return [...interests.filter((i) => common.has(i)), ...interests.filter((i) => !common.has(i))]
    .slice(0, limit)
    .map((name) => ({ name, common: common.has(name) }))
}
