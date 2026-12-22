import { AutoModelForCausalLM, AutoTokenizer, env, Tensor } from "@huggingface/transformers"

const tools = [
  { type: "function", function: {
    name: "search_restaurants",
    description: "Find menu options. Extract a short singular English dish or cuisine name, e.g. dosa. Omit quantity, diet, prices, adjectives and filler. Use empty query for general recommendations.",
    parameters: { type: "object", properties: { query: { type: "string" } }, required: ["query"] },
  } },
  { type: "function", function: {
    name: "view_cart", description: "Read current basket contents and total.",
    parameters: { type: "object", properties: {} },
  } },
]

export async function loadModel(localPath?: string) {
  const id = localPath || "onnx-community/Qwen3-0.6B-ONNX"
  env.allowLocalModels = !!localPath
  env.allowRemoteModels = !localPath
  const revision = localPath ? "main" : "79346d370dfae34801d26993fda9ae2372900fd0"
  const tokenizer = await AutoTokenizer.from_pretrained(id, { revision })
  const gpu = (navigator as Navigator & { gpu?: { requestAdapter(): Promise<unknown> } }).gpu
  const device = !localPath && await gpu?.requestAdapter() ? "webgpu" : undefined
  const model = await AutoModelForCausalLM.from_pretrained(id, { revision, device, dtype: "q4" })
  return async (message: string) => {
    const prompt = tokenizer.apply_chat_template([
      { role: "system", content: "Call exactly one tool for the English or Hinglish food request. Never place orders. Example: 'yaar paneer khane ka mann hai' means search for paneer." },
      { role: "user", content: message },
    ], { tools, ...{ enable_thinking: false }, add_generation_prompt: true, tokenize: false })
    const inputs = tokenizer(String(prompt), { add_special_tokens: false })
    const output = await model.generate({ ...inputs, max_new_tokens: 60, do_sample: false })
    if (!(output instanceof Tensor)) throw new Error("Unexpected model output")
    const completion = tokenizer.decode(output.tolist()[0].slice(inputs.input_ids.dims[1]), { skip_special_tokens: true })
    const match = /^\s*<tool_call>\s*([^<]+)\s*<\/tool_call>\s*$/.exec(completion)
    if (!match) throw new Error("Expected one tool call")
    return JSON.parse(match[1])
  }
}
