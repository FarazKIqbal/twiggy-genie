import { loadModel } from "./model"

loadModel().then((ask) => {
  self.onmessage = async ({ data }) => {
    try {
      self.postMessage(await ask(data))
    } catch {
      self.postMessage(false)
    }
  }
  self.postMessage(true)
}).catch(() => self.postMessage(false))
