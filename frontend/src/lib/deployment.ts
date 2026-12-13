export type DeploymentSnapshot = {
  schema: string; observed_at: string; running_version: string|null; installed_version: string|null;
  mode: string; database: string; migration: string[]|null; queue: Record<string,number>|null; checks_complete: boolean;
  storage: {exists:boolean; disk:{free_bytes:number;total_bytes:number}|null};
  worker:{status:string;reason:string}; scheduler:{status:string;reason:string}; backup:{status:string;reason:string};
  commands:Record<string,string>;
};
