export type Role = 'owner'|'editor'|'viewer';
export type Workspace = {id:string;name:string;role:Role};
export type Member = {user_id:string;email:string;role:Role};
export type AuditEvent = {id:string;action:string;target:string|null;detail:string;created:number;actor:string};
export type Health = {status:string;database:string;mode:string;generation:string;retrieval_engine:string;cache:string;ingestion_worker:boolean;reranker:string};
export type Stats = {documents:number;chunks:number;queries:number;avg_latency_ms:number;supported_rate:number};
export type Document = {id:string;name:string;mode:string;created:number;chunks:number};
export type Job = {id:string;name:string;status:string;attempts:number;error:string|null;document_id:string|null};
export type Citation = {number:number;document:string;document_id:string;page:number;excerpt:string;rrf_score:number};
export type Answer = {answer:string;supported:boolean;citations:Citation[];retrieved:number;latency_ms:number;cache_hit:boolean;rerank_status:string;mode:string;retrieval_engine:string};
export type History = {question:string;answer:string;latency:number;supported:number;created:number};
export type Evaluation = {k:number;mode:string;retrieval_engine:string;results:Record<string,{hit_at_k:number;mrr:number;cases:{question:string;expected:string;rank:number|null;rerank_status:string}[]}>};
export class ApiError extends Error { constructor(public status:number,message:string){super(message)} }
export async function api<T>(path:string,token:string,options:RequestInit={}):Promise<T>{
 const headers=new Headers(options.headers);if(token)headers.set('Authorization',`Bearer ${token}`);if(options.body && !(options.body instanceof FormData))headers.set('Content-Type','application/json');
 const response=await fetch('/api'+path,{...options,headers}); const data=await response.json();
 if(!response.ok)throw new ApiError(response.status,typeof data.detail==='string'?data.detail:JSON.stringify(data.detail??data));return data as T;
}
export const json=(data:unknown):RequestInit=>({method:'POST',body:JSON.stringify(data)});
