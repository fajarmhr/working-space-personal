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
