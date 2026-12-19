import Foundation

enum BLEError: LocalizedError {
    case message(String)
    var errorDescription:String? { switch self {case .message(let text):return text} }
}
extension Data {var byteArray: [UInt8] {Array(self)}}
@main struct Codec {
    static func main() {
        do {
            let args = CommandLine.arguments
            guard args.count == 2 else {exit(2)}
            let data = FileHandle.standardInput.readDataToEndOfFile()
            guard data.count <= 16*1024*1024 else {exit(2)}
            let cipher = NinebotTEA()
            let result: Data
            switch args[1] {
            case "decode": result=try cipher.decrypt(data)
            case "encode": result=cipher.encrypt(data)
            default:exit(2)
            }
            FileHandle.standardOutput.write(result)
        } catch { fputs(error.localizedDescription+"\n",stderr);exit(1) }
    }
}
