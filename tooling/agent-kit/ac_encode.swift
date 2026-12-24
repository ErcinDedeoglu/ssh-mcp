// Sentence vectors for ac_search.py from macOS's own English model: texts in on stdin, never as arguments; no download.
import Foundation
import NaturalLanguage

guard let model = NLEmbedding.sentenceEmbedding(for: .english) else { exit(3) }
let texts = try JSONDecoder().decode([String].self, from: FileHandle.standardInput.readDataToEndOfFile())
for text in texts {
    let vector = model.vector(for: text) ?? []
    let length = max(sqrt(vector.reduce(0) { $0 + $1 * $1 }), 1e-12)
    let bytes = vector.map { Float($0 / length) }.withUnsafeBytes { Data($0) }
    print("\(model.revision):\(bytes.base64EncodedString())")
}
