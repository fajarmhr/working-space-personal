export type HuaweiBatchPingKind = 's1u' | 'gn' | 'om'

export interface HuaweiBatchPingService {
  source_ips: string[]
  source_subnets: string[]
  vpn: string
  vpn_suggestions: string[]
  destination_count: number
}

export interface HuaweiBatchPingInspection {
  node: string
  ran_count: number
  ran_vpns: string[]
  services: Record<HuaweiBatchPingKind, HuaweiBatchPingService>
}

export interface HuaweiBatchPingOptions {
  service: HuaweiBatchPingKind
  source_ip: string
  vpn: string
  format: 'xlsx' | 'txt'
}

export interface HuaweiOmPingScript {
  node: string
  script: string
  target_count: number
}

export interface HuaweiOmPingResult {
  destination_ip: string
  loss_percent: number
  result: string
  sent: number | null
  received: number | null
  lost: number | null
}
