import Foundation

/// 九号 DIS/TFT 固件容器的 TEA 变体加解密（与 NinebotTea.java 逐行对应）。
struct NinebotTEA {
    private static let defaultKey: [UInt8] = [
        0xFE, 0x80, 0x1C, 0xB2,
        0xD1, 0xEF, 0x41, 0xA6,
        0xA4, 0x17, 0x31, 0xF5,
        0xA0, 0x68, 0x24, 0xF0,
    ]
    private static let delta: UInt32 = 0x9E37_79B9
    private static let rounds = 32

    func encrypt(_ input: Data) -> Data {
        let padded = Self.padWithChecksum(input.byteArray)
        var output = [UInt8](repeating: 0, count: padded.count)
        var key = Self.initialKey()
        var previous: (UInt32, UInt32) = (0, 0)
        var processed = 0
        var offset = 0

        while offset + 8 <= padded.count {
            if processed == 1024 {
                key = Self.updateKey(key)
                processed = 0
            }
            var y = Self.readU32(padded, offset) ^ previous.0
            var z = Self.readU32(padded, offset + 4) ^ previous.1
            var sum: UInt32 = 0
            for _ in 0..<Self.rounds {
                sum = sum &+ Self.delta
                y = y &+ (((z << 4) &+ key[0]) ^ (z &+ sum) ^ ((z >> 5) &+ key[1]))
                z = z &+ (((y << 4) &+ key[2]) ^ (y &+ sum) ^ ((y >> 5) &+ key[3]))
            }
            Self.writeU32(&output, offset, y)
            Self.writeU32(&output, offset + 4, z)
            previous = (y, z)
            processed += 8
            offset += 8
        }
        return Data(output)
    }

    func decrypt(_ input: Data) throws -> Data {
        guard !input.isEmpty, input.count % 8 == 0 else {
            throw BLEError.message("加密固件大小必须是 8 的倍数")
        }
        let source = input.byteArray
        var plain = [UInt8](repeating: 0, count: source.count)
        var key = Self.initialKey()
        var previous: (UInt32, UInt32) = (0, 0)
        var processed = 0
        var offset = 0

        while offset < source.count {
            if processed == 1024 {
                key = Self.updateKey(key)
                processed = 0
            }
            var y = Self.readU32(source, offset)
            var z = Self.readU32(source, offset + 4)
            var sum = Self.delta &* UInt32(Self.rounds)
            for _ in 0..<Self.rounds {
                z = z &- (((y << 4) &+ key[2]) ^ (y &+ sum) ^ ((y >> 5) &+ key[3]))
                y = y &- (((z << 4) &+ key[0]) ^ (z &+ sum) ^ ((z >> 5) &+ key[1]))
                sum = sum &- Self.delta
            }
            Self.writeU32(&plain, offset, y ^ previous.0)
            Self.writeU32(&plain, offset + 4, z ^ previous.1)
            previous = (Self.readU32(source, offset), Self.readU32(source, offset + 4))
            processed += 8
            offset += 8
        }

        let expected = Self.readU32(plain, plain.count - 4)
        let actual = Self.checksum(plain, plain.count - 4)
        guard expected == actual else {
            throw BLEError.message("TEA 校验和不匹配")
        }
        return Data(plain[0..<(plain.count - 4)])
    }

    // MARK: - 内部

    private static func padWithChecksum(_ input: [UInt8]) -> [UInt8] {
        var aligned = (input.count + 3) & ~3
        if aligned & 7 == 0 {
            aligned += 4
        }
        var data = [UInt8](repeating: 0, count: aligned)
        data.replaceSubrange(0..<input.count, with: input)
        let value = checksum(data, data.count)
        data.append(contentsOf: [
            UInt8(value & 0xFF),
            UInt8((value >> 8) & 0xFF),
            UInt8((value >> 16) & 0xFF),
            UInt8((value >> 24) & 0xFF),
        ])
        return data
    }

    private static func checksum(_ data: [UInt8], _ length: Int) -> UInt32 {
        var sum: UInt32 = 0
        var offset = 0
        while offset + 4 <= length {
            sum = sum &+ readU32(data, offset)
            offset += 4
        }
        let folded = ((sum >> 16) & 0xFFFF) | ((sum & 0xFFFF) << 16)
        return ~folded
    }

    private static func initialKey() -> [UInt32] {
        (0..<4).map { readU32(defaultKey, $0 * 4) }
    }

    private static func updateKey(_ key: [UInt32]) -> [UInt32] {
        (0..<4).map { index in
            let value = key[index]
            var updated: UInt32 = 0
            for byteIndex in 0..<4 {
                let source = (value >> UInt32(byteIndex * 8)) & 0xFF
                let transformed = (source &+ UInt32(index * 4 + byteIndex)) & 0xFF
                updated |= transformed << UInt32(byteIndex * 8)
            }
            return updated
        }
    }

    private static func readU32(_ data: [UInt8], _ offset: Int) -> UInt32 {
        guard offset >= 0, offset + 4 <= data.count else { return 0 }
        return UInt32(data[offset])
            | (UInt32(data[offset + 1]) << 8)
            | (UInt32(data[offset + 2]) << 16)
            | (UInt32(data[offset + 3]) << 24)
    }

    private static func writeU32(_ data: inout [UInt8], _ offset: Int, _ value: UInt32) {
        guard offset >= 0, offset + 4 <= data.count else { return }
        data[offset] = UInt8(value & 0xFF)
        data[offset + 1] = UInt8((value >> 8) & 0xFF)
        data[offset + 2] = UInt8((value >> 16) & 0xFF)
        data[offset + 3] = UInt8((value >> 24) & 0xFF)
    }
}
