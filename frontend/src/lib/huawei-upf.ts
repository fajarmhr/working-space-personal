export const huaweiTdfMime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

export type HuaweiInitialExtension = 'txt' | 'ini' | 'conf' | 'cfg'

interface HuaweiInterfaceOptions {
  include_phif: boolean
  include_glif: boolean
}

interface HuaweiTdfDefaults extends HuaweiInterfaceOptions {
  location: string
  local_operator: string
  local_ne: string
}

export interface HuaweiTdfInspection {
  nodes: string[]
  defaults: HuaweiTdfDefaults
}

export interface HuaweiTdfOptions extends HuaweiTdfDefaults {
  source_node: string
}

export interface HuaweiInitialAdvancedOptions {
  ipv4_mtu: number
  ipv6_mtu: number
  slice_enabled: boolean
  license_id: string
  license_enabled: boolean
}

interface HuaweiInitialSummary {
  vrfs: number
  logical_ipv4: number
  logical_ipv6: number
}

export interface HuaweiInitialInspection {
  nodes: string[]
  node_summaries: (HuaweiInitialSummary & { node: string; hostname: string; glif: number })[]
  defaults: HuaweiInitialAdvancedOptions & HuaweiInterfaceOptions
  extensions: HuaweiInitialExtension[]
}

export interface HuaweiInitialOptions extends HuaweiInterfaceOptions {
  node: string
  hostname: string
  extension: HuaweiInitialExtension
  advanced?: HuaweiInitialAdvancedOptions
}

export interface HuaweiInitialResult {
  name: string
  content: string
  summary: HuaweiInitialSummary
}
