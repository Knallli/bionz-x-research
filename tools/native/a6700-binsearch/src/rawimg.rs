//! Raw-image helpers (F-205): little-endian 64-bit pointer search and a table dump.
//! JSON contract shared with the pure-Python fallback in `tools/research/a6700_binsearch.py`.

use crate::json;

/// Every offset (any alignment) at which the 8 little-endian bytes of `value` occur.
pub fn find_u64(data: &[u8], value: u64) -> Vec<usize> {
    let needle = value.to_le_bytes();
    if data.len() < 8 {
        return vec![];
    }
    (0..=data.len() - 8).filter(|&i| data[i..i + 8] == needle).collect()
}

pub fn ptr(data: &[u8], base: u64, values: &[u64]) -> String {
    let rows: Vec<String> = values
        .iter()
        .map(|&v| {
            let hits: Vec<String> = find_u64(data, v)
                .into_iter()
                .map(|o| json::obj(&[("off", json::hex(o as u64)), ("va", json::hex(base.wrapping_add(o as u64)))]))
                .collect();
            json::obj(&[("value", json::hex(v)), ("hits", json::arr(&hits))])
        })
        .collect();
    json::arr(&rows)
}

/// `count` records of `size` bytes at `off`, each as little-endian 32-bit words (`size` multiple of 4).
pub fn table(data: &[u8], base: u64, off: usize, size: usize, count: usize) -> Result<String, String> {
    if size == 0 || size % 4 != 0 {
        return Err("--size must be a non-zero multiple of 4".into());
    }
    let end = size.checked_mul(count).and_then(|n| n.checked_add(off)).ok_or("table range overflows")?;
    if end > data.len() {
        return Err(format!("table ends at 0x{end:X}, past the file size 0x{:X}", data.len()));
    }
    let rows: Vec<String> = (0..count)
        .map(|k| {
            let o = off + k * size;
            let words: Vec<String> = data[o..o + size]
                .chunks_exact(4)
                .map(|c| format!("\"{:08x}\"", u32::from_le_bytes([c[0], c[1], c[2], c[3]])))
                .collect();
            json::obj(&[
                ("index", k.to_string()),
                ("off", json::hex(o as u64)),
                ("va", json::hex(base.wrapping_add(o as u64))),
                ("words", json::arr(&words)),
            ])
        })
        .collect();
    Ok(json::arr(&rows))
}

pub fn ptr_text(data: &[u8], base: u64, values: &[u64]) -> String {
    values
        .iter()
        .map(|&v| {
            let hits: Vec<String> = find_u64(data, v)
                .into_iter()
                .map(|o| format!("off 0x{o:x} (va 0x{:x})", base.wrapping_add(o as u64)))
                .collect();
            format!("0x{v:x} -> {}", if hits.is_empty() { "none".to_string() } else { hits.join(", ") })
        })
        .collect::<Vec<_>>()
        .join("\n")
}

pub fn table_text(data: &[u8], off: usize, size: usize, count: usize) -> Result<String, String> {
    if size == 0 || size % 4 != 0 {
        return Err("--size must be a non-zero multiple of 4".into());
    }
    let end = size.checked_mul(count).and_then(|n| n.checked_add(off)).ok_or("table range overflows")?;
    if end > data.len() {
        return Err(format!("table ends at 0x{end:X}, past the file size 0x{:X}", data.len()));
    }
    Ok((0..count)
        .map(|k| {
            let o = off + k * size;
            let words: Vec<String> = data[o..o + size]
                .chunks_exact(4)
                .map(|c| format!("{:08x}", u32::from_le_bytes([c[0], c[1], c[2], c[3]])))
                .collect();
            format!("{k:2} off 0x{o:x}  {}", words.join(" "))
        })
        .collect::<Vec<_>>()
        .join("\n"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_unaligned_pointers_and_reports_va() {
        let mut d = vec![0u8; 5];
        d.extend_from_slice(&0xFFFF_FFC0_0123_4567u64.to_le_bytes());
        d.extend_from_slice(&[1; 3]);
        assert_eq!(find_u64(&d, 0xFFFF_FFC0_0123_4567), vec![5]);
        let j = ptr(&d, 0x1000, &[0xFFFF_FFC0_0123_4567, 7]);
        assert!(j.contains("\"va\":\"0x1005\""), "{j}");
        assert!(j.contains("\"hits\":[]"), "{j}");
    }

    #[test]
    fn table_rows_and_bounds() {
        let d: Vec<u8> = (0..16u8).collect();
        let j = table(&d, 0, 4, 8, 1).unwrap();
        assert!(j.contains("\"07060504\",\"0b0a0908\""), "{j}");
        assert!(table(&d, 0, 4, 8, 2).is_err());
        assert!(table(&d, 0, 0, 6, 1).is_err());
        assert_eq!(table_text(&d, 4, 8, 1).unwrap(), " 0 off 0x4  07060504 0b0a0908");
        assert_eq!(ptr_text(&d, 0, &[9]), "0x9 -> none");
    }
}
