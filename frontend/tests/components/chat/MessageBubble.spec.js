/**
 * MessageBubble 组件单元测试
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import MessageBubble from '@/components/chat/MessageBubble.vue'
import { NAvatar, NDropdown } from 'naive-ui'

describe('MessageBubble', () => {
  const mockMessage = {
    id: 'msg123',
    content: 'Hello World!',
    sent_at: '2025-11-15T10:00:00Z',
    is_read: false,
    sender_id: 'user123'
  }

  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('渲染测试', () => {
    it('应该正确渲染讯息内容', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toContain('Hello World!')
    })

    it('应该为自己的讯息添加正确的 CSS 类别', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const bubble = wrapper.find('.message-bubble')
      expect(bubble.classes()).toContain('message-own')
    })

    it('应该为对方的讯息添加正确的 CSS 类别', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const bubble = wrapper.find('.message-bubble')
      expect(bubble.classes()).toContain('message-other')
    })

    it('应该为自己的讯息使用蓝色背景', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const content = wrapper.find('.message-content')
      expect(content.classes()).toContain('bg-blue-500')
      expect(content.classes()).toContain('text-white')
    })

    it('应该为对方的讯息使用灰色背景', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const content = wrapper.find('.message-content')
      expect(content.classes()).toContain('bg-gray-100')
      expect(content.classes()).toContain('text-gray-900')
    })
  })

  describe('头像显示', () => {
    it('应该在对方讯息显示头像', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false,
          showAvatar: true,
          otherUserAvatar: 'https://example.com/avatar.jpg'
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.find('.message-avatar').exists()).toBe(true)
    })

    it('应该在自己的讯息不显示头像', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.find('.message-avatar').exists()).toBe(false)
    })

    it('应该在 showAvatar 为 false 时不显示头像', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false,
          showAvatar: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.find('.message-avatar').exists()).toBe(false)
    })
  })

  describe('已读状态', () => {
    it('应该在已读时显示「✓✓ 已读」', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: { ...mockMessage, is_read: true },
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toContain('✓✓ 已读')
    })

    it('应该在未读时显示「✓ 已送达」', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: { ...mockMessage, is_read: false },
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toContain('✓ 已送达')
    })

    it('应该在对方讯息不显示已读状态', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: { ...mockMessage, is_read: true },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).not.toContain('✓✓')
      expect(wrapper.text()).not.toContain('已读')
    })
  })

  describe('时间格式化', () => {
    it('应该显示「刚刚」对于 1 分钟内的讯息', () => {
      const now = new Date()
      const wrapper = mount(MessageBubble, {
        props: {
          message: {
            ...mockMessage,
            sent_at: new Date(now.getTime() - 30 * 1000).toISOString() // 30 秒前
          },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toContain('刚刚')
    })

    it('应该显示「X 分钟前」对于 1 小时内的讯息', () => {
      const now = new Date()
      const wrapper = mount(MessageBubble, {
        props: {
          message: {
            ...mockMessage,
            sent_at: new Date(now.getTime() - 30 * 60 * 1000).toISOString() // 30 分钟前
          },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toMatch(/\d+ 分钟前/)
    })

    it('应该显示「X 小时前」对于 24 小时内的讯息', () => {
      const now = new Date()
      const wrapper = mount(MessageBubble, {
        props: {
          message: {
            ...mockMessage,
            sent_at: new Date(now.getTime() - 5 * 60 * 60 * 1000).toISOString() // 5 小时前
          },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toMatch(/\d+ 小时前/)
    })

    it('应该显示「X 天前」对于 7 天内的讯息', () => {
      const now = new Date()
      const wrapper = mount(MessageBubble, {
        props: {
          message: {
            ...mockMessage,
            sent_at: new Date(now.getTime() - 3 * 24 * 60 * 60 * 1000).toISOString() // 3 天前
          },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.text()).toMatch(/\d+ 天前/)
    })

    it('应该为超过 7 天的讯息显示日期', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: {
            ...mockMessage,
            sent_at: '2025-01-01T10:00:00Z' // 很久以前
          },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      // 应该包含月份或日期
      const text = wrapper.text()
      expect(text).toMatch(/\d+/)
    })

    it('应该处理缺少 sent_at 的情况', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: {
            id: 'msg123',
            content: 'Test message',
            sent_at: null
          },
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.find('.message-time').text()).toBe('')
    })
  })

  describe('删除讯息功能', () => {
    it('应该在右键点击自己的讯息时显示下拉选单', async () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const content = wrapper.find('.message-content')

      // 触发右键点击
      await content.trigger('contextmenu')

      // 检查下拉选单是否显示（透过 showDropdown ref）
      expect(wrapper.vm.showDropdown).toBe(true)
    })

    it('应该发射 delete 事件当选择删除选项', async () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      // 调用 handleDropdownSelect 方法
      wrapper.vm.handleDropdownSelect('delete')

      // 检查是否发射 delete 事件
      expect(wrapper.emitted('delete')).toBeTruthy()
      expect(wrapper.emitted('delete')[0]).toEqual(['msg123'])
    })

    it('应该在选择后关闭下拉选单', async () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      // 打开选单
      wrapper.vm.showDropdown = true

      // 选择删除
      wrapper.vm.handleDropdownSelect('delete')

      expect(wrapper.vm.showDropdown).toBe(false)
    })

    it('应该防止右键点击的预设行为', async () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const content = wrapper.find('.message-content')
      const event = new Event('contextmenu')
      const preventDefaultSpy = vi.spyOn(event, 'preventDefault')

      // 调用 handleContextMenu
      wrapper.vm.handleContextMenu(event)

      expect(preventDefaultSpy).toHaveBeenCalled()
    })

    it('应该在对方讯息不显示右键选单', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      // 对方讯息应该没有 NDropdown 组件
      expect(wrapper.findComponent(NDropdown).exists()).toBe(false)
    })
  })

  describe('Props 验证', () => {
    it('应该正确接收 message prop', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.props('message')).toEqual(mockMessage)
    })

    it('应该正确接收 isOwn prop', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.props('isOwn')).toBe(true)
    })

    it('应该有 isOwn 的预设值 false', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.props('isOwn')).toBe(false)
    })

    it('应该正确接收 showAvatar prop', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false,
          showAvatar: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.props('showAvatar')).toBe(false)
    })

    it('应该有 showAvatar 的预设值 true', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.props('showAvatar')).toBe(true)
    })

    it('应该正确接收 otherUserAvatar prop', () => {
      const avatarUrl = 'https://example.com/avatar.jpg'
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: false,
          otherUserAvatar: avatarUrl
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      expect(wrapper.props('otherUserAvatar')).toBe(avatarUrl)
    })
  })

  describe('Dropdown 选项', () => {
    it('应该有正确的 dropdown 选项', () => {
      const wrapper = mount(MessageBubble, {
        props: {
          message: mockMessage,
          isOwn: true
        },
        global: {
          components: { NAvatar, NDropdown }
        }
      })

      const options = wrapper.vm.dropdownOptions
      expect(options).toHaveLength(1)
      expect(options[0].label).toBe('删除讯息')
      expect(options[0].key).toBe('delete')
    })
  })
})
